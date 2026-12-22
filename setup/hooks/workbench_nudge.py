#!/usr/bin/env python3
"""PostToolUseFailure(Bash) hook: when a run of failed Bash calls looks stuck (by
default the 3rd in a row) or its errors alternate, tell Claude once per run to stop
retrying and hand the error to a debugger (idea from token-optimizer). Errors are
compared as hashes held in memory only.

The streak is counted from the session log, so no state file and no hook on
successful calls are needed. Silent otherwise. Turn off with
WORKBENCH_DISABLED_HOOKS=nudge.
"""
import hashlib
import json
import os
import re
import sys

from workbench_math import bayesian_stuck_prob, damping_state, escalation_model
from workbench_modes import AGENTS

LIMIT = 3
STUCK = 0.8  # P(stuck) from which to speak: crossed at the 3rd failure with the model's defaults
# The form workbench_trim_tests.wrap() gives a command; its random key differs on every run.
WRAPPED = re.compile(r'set -o pipefail; (.*) 2>&1 \| "[^"]*" "[^"]*workbench_trim_tests\.py" --collect \w+; .*')
TEXT = ("Workbench: %d Bash calls in a row have failed (%s). Stop blind retries: send ONLY the error tail "
        "and path:line to a fresh %s. Still failing: one %s reviewer diagnosis, else ask the user.")

SAME = ("Workbench: the same command failed twice. Do not run it again unchanged: find the cause first "
        "(for a failing test, hand only the error output to %s).")
# (in TEXT, in SAME): the second pair is for modes that park the debugger agent
HELPER = ("debugger subagent", "the debugger agent")
FALLBACK = ("general-purpose subagent (sonnet)", "a general-purpose subagent (sonnet)")


def entries(path, size=400_000):
    """Parsed lines from the end of a session log (the first may be cut, so it is skipped if broken)."""
    try:
        with open(path, "rb") as f:
            f.seek(max(0, os.path.getsize(path) - size))
            lines = f.read().decode("utf-8", "ignore").splitlines()
    except OSError:
        return []
    out = []
    for line in lines:
        try:
            out.append(json.loads(line))
        except ValueError:
            pass
    return out


def blocks(items, role):
    for item in items:
        if item.get("type") == role and isinstance((item.get("message") or {}).get("content"), list):
            for block in item["message"]["content"]:
                if isinstance(block, dict):
                    yield block


def failures(items, current=None):
    """The failed Bash results at the end of the log, oldest first, without the current call."""
    bash = {b.get("id") for b in blocks(items, "assistant") if b.get("type") == "tool_use" and b.get("name") == "Bash"}
    results = [b for b in blocks(items, "user") if b.get("type") == "tool_result" and b.get("tool_use_id") in bash
               and b.get("tool_use_id") != current]
    run = []
    for result in reversed(results):
        if result.get("is_error") is not True or "doesn't want to proceed" in str(result.get("content")):
            break
        run.append(result)
    return run[::-1]


def streak(items, current=None):
    """Failed Bash results in a row at the end of the log, plus the current failure."""
    return len(failures(items, current)) + 1


def signature(error):
    """Hash of the last lines of an error, without what differs from run to run."""
    if isinstance(error, list):
        error = "\n".join(str(b.get("text", "")) for b in error if isinstance(b, dict))
    lines = [x.strip() for x in str(error or "").splitlines()]
    lines = [x for x in lines if x and "full output:" not in x and not x.lower().startswith("exit code")]
    tail = re.sub(r"0x[0-9a-f]+|\d+", "N", "\n".join(lines[-5:]).lower())
    return hashlib.sha256(tail.encode("utf-8", "replace")).hexdigest()[:16]


def verdict(signatures):
    """Why to stop retrying after these failures in a row, or None."""
    if damping_state(signatures) == "oscillating":
        return "the errors alternate"
    p = bayesian_stuck_prob(len(signatures))
    return "stuck probability about %d%%, estimated" % round(100 * p) if p >= STUCK else None


def directive(signatures, helpers=HELPER):
    """The text for the failure that first makes the run look stuck, else None.

    Also returns whether an earlier failure of the same run already did, so nothing is said twice.
    """
    spoken = any(verdict(signatures[:n]) for n in range(1, len(signatures)))
    why = None if spoken else verdict(signatures)
    return (TEXT % (len(signatures), why, helpers[0], escalation_model("reviewer")) if why else None), spoken


SECRET = re.compile(r"(?i)\b(token|key|secret|passw\w*|auth\w*|bearer)\b(\s*[=:]\s*|\s+)\S+")
PATH_LINE = re.compile(r"[\w./\\-]*[\w-]\.\w{1,5}:\d+")


def packet(command, error):
    """A handoff of at most ~200 chars for the debugger: the command and up to 3 path:line refs.

    The error text itself is never quoted (errors can hold secrets; the debugger reads the log)."""
    if isinstance(error, list):
        error = "\n".join(str(b.get("text", "")) for b in error if isinstance(b, dict))
    text = str(error or "")
    refs = list(dict.fromkeys(PATH_LINE.findall(text)))[-3:]
    cmd = SECRET.sub(r"\1 [x]", unwrap(str(command or "")))[:100]
    return " Packet: cmd=%r; at=%s." % (cmd, ",".join(refs) or "-") if cmd or refs else ""


def unwrap(command):
    found = WRAPPED.fullmatch(command or "")
    return found.group(1) if found else command


def repeated(items, command, current=None):
    """True if this exact command already failed once since the last successful Bash call."""
    used = {b.get("id"): (b.get("input") or {}).get("command") for b in blocks(items, "assistant")
            if b.get("type") == "tool_use" and b.get("name") == "Bash"}
    same = 0
    for result in reversed([b for b in blocks(items, "user") if b.get("type") == "tool_result"]):
        if result.get("tool_use_id") not in used or result.get("tool_use_id") == current:
            continue
        if result.get("is_error") is not True or "doesn't want to proceed" in str(result.get("content")):
            break
        same += unwrap(used[result["tool_use_id"]]) == unwrap(command)
    return same == 1


def main():
    if {"nudge", "all"} & set(os.environ.get("WORKBENCH_DISABLED_HOOKS", "").replace(",", " ").split()):
        return 0
    try:
        from workbench_session import active_mode, chosen_default
        if chosen_default():  # like a fresh install: no advice
            return 0
        data = json.loads(sys.stdin.buffer.read())
        if data.get("is_interrupt") or data.get("tool_name", "Bash") != "Bash":
            return 0
        items = entries(data["transcript_path"])
        earlier = failures(items, data.get("tool_use_id"))
        helpers = FALLBACK if "debugger" in AGENTS.get(active_mode(), {}).get("off", ()) else HELPER
        text, spoken = directive([signature(r.get("content")) for r in earlier] + [signature(data.get("error"))],
                                 helpers)
        command = (data.get("tool_input") or {}).get("command")
        again = bool(command) and repeated(items, command, data.get("tool_use_id"))
        if text or (not spoken and again):
            extra = packet(command, data.get("error"))
    except Exception:
        return 0
    if not text and not spoken and again:
        text = SAME % helpers[1]
    if text:
        text += extra
        print(json.dumps({"hookSpecificOutput": {"hookEventName": "PostToolUseFailure",
                                                 "additionalContext": text}}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
