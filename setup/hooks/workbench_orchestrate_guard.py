#!/usr/bin/env python3
"""PreToolUse(Edit|Write|MultiEdit|NotebookEdit) hook: big or risky work goes through the orchestrator first.

Two triggers, denied with a short directive that names the three ways out, and kept denied until one holds:
  A  a file whose path has a high-risk word (auth, payment, migration, deploy, ...) is edited
  B  the 3rd distinct code file of one turn (workbench_router.py resets the count on every prompt)
  C  a code file outside the "Owned files" list of PLAN.md (only when PLAN.md has such a list; it is lifted by
     adding the file to that list, so L1 work with no list is never touched)
In default mode (no mode file) only A applies; B and C are off.
Ways out of A and B: a PLAN.md exists (project folder or git root); the user approved (state); the transcript shows a
chief-orchestrator/architect subagent call at a byte offset after the last deny (or after the router's
arm_offset for a new L3 prompt); or the edit is by a subagent (agent_id) in a session where one ran.
PLAN.md, PROGRESS.md, SESSION_NOTES.md and test files are exempt. Any error allows the edit. Turn off with WORKBENCH_DISABLED_HOOKS=orchestrate.
"""
import fnmatch
import json
import os
import re
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

TAIL = 400000  # bytes of the transcript that are read
RISK = frozenset((
    "auth authn authz authentication authorization login logout oauth oauth2 jwt session sessions payment payments "
    "billing checkout wallet trade trades trading order orders broker migration migrations schema deploy deployment "
    "terraform k8s kubernetes helm security secret secrets credential credentials").split())
WEAK = frozenset("order orders session sessions schema login logout".split())  # only a whole dir name / code file stem
RISK_FILES = ("limits.py", "workbench_guard.py")
EXEMPT_NAMES = {"plan.md", "progress.md", "session_notes.md"}
CODE = frozenset(
    "py js jsx ts tsx mjs cjs go rs java kt cs rb php c h cpp hpp swift sh ps1 sql vue svelte html css scss lua dart "
    "ipynb".split())
DOCS = frozenset("md txt rst png jpg jpeg gif svg webp ico pdf csv".split())
TEST = re.compile(r"(?:^|/)(?:tests?|__tests__|spec)/|(?:^|/)test_[^/]*$|_test\.[^/]*$|\.(?:test|spec)\.[^/]*$", re.I)
AGENT = re.compile(r'"subagent_type"\s*:\s*"(?:[\w-]*:)?(?:chief-orchestrator|architect)"')
AGENT_B = re.compile(AGENT.pattern.encode("ascii"))
DISPATCH_B = re.compile(rb'"subagent_type"\s*:\s*"')
WORDS = re.compile(r"[A-Z]+(?![a-z])|[A-Z]?[a-z]+|\d+")

DIRECTIVE = ("Workbench orchestrate guard: %s Stop editing directly. Invoke the chief-orchestrator workflow now "
             "(/orchestrate): size the task L2 or L3, dispatch scout and architect first, show the plan to the user "
             "in plain language, and wait for their OK before any edit. Once the user agrees (or a PLAN.md exists) "
             "this guard stays quiet.")
# After Default the orchestrator, architect and /orchestrate are parked: same stop, a way out that needs none of them
DIRECTIVE_DEFAULT = ("Workbench guard: %s Stop editing. Write a short PLAN.md yourself (goal, files, risk, how to check), "
                     "show it to the user in plain language and wait for their OK before any edit. Once the user agrees "
                     "this guard stays quiet.")
WHY = {"A": "this file touches a high-risk area (%s).",
       "B": "this is the 3rd code file edited in one turn, so the change is bigger than a single fix."}


OWNED_HEAD = re.compile(r"^\s*(?:#+\s*)?(?:\*\*)?(?:owned[ _-]?files?|file[ _-]?ownership|소유\s*파일)(?:\*\*)?\s*:?\s*(.*)$", re.I)
OWNED_PATH = re.compile(r"[\w@.*?/\\-]*[\w*/-]")
OWN_DENY = ("Workbench ownership guard: %s is not in the Owned files list of PLAN.md. Add it there (with its owner) "
            "or ask the user; do not edit files another part owns.")


def plan_owned(root, cwd):
    """Patterns from the Owned files list of the nearest PLAN.md, or None when there is no list.

    A list is a heading or "Owned files:" line followed by bullets (or items after the colon). In a bullet,
    "dir/: a.py, b.py" means dir/a.py and dir/b.py; text after " (" or " - " is a note."""
    for folder in dict.fromkeys(f for f in (root, cwd) if f):
        try:
            with open(os.path.join(folder, "PLAN.md"), encoding="utf-8-sig") as f:
                lines = f.read(60000).splitlines()
        except OSError:
            continue
        found, inside = [], False
        for line in lines:
            head = OWNED_HEAD.match(line)
            if head and not inside:
                inside = True
                found += owned_items(head.group(1))
            elif inside:
                if re.match(r"\s*(?:[-*+]|\d+[.)])\s+", line):
                    found += owned_items(re.sub(r"^\s*(?:[-*+]|\d+[.)])\s+", "", line))
                elif line.strip() and not line.startswith((" ", "\t")):
                    break
        if found:
            return found
    return None


def owned_items(text):
    text = re.sub(r"\s*\([^)]*\)", "", text.replace("`", ""))  # "(new)", "(HOOKS appended)" are notes
    text = re.split(r"\s+(?:-\s|\u2014)", text)[0]
    base = ""
    head, colon, rest = text.partition(":")
    if colon and head.strip().endswith("/") and "," not in head and " " not in head.strip():
        base, text = head.strip(), rest
    out = []
    for token in re.split(r"[,\s]+", text):
        token = token.strip("*;")
        if token and OWNED_PATH.fullmatch(token) and ("/" in token or "." in token or "*" in token or base):
            out.append((base + token).replace("\\", "/").lstrip("./"))
    return out


def covered(rel, patterns):
    low = rel.lower()
    for p in patterns:
        p = p.lower().rstrip("/")
        if low == p or low.startswith(p + "/") or fnmatch.fnmatchcase(low, p) or low.endswith("/" + p):
            return True
    return False


def state_path(data):
    from workbench_state import state_dir, state_key
    key = state_key(data.get("session_id"))
    return os.path.join(state_dir(), "orch-%s.json" % key) if key else None


def load(path):
    try:
        with open(path, encoding="utf-8") as f:
            state = json.load(f)
        if isinstance(state, dict):
            return state
    except (OSError, ValueError):
        pass
    return {}


def tokens(rel):
    out = set()
    for part in rel.split("/"):
        out.update(w.lower() for w in WORDS.findall(part))
    return out


def risky(rel):
    low = rel.lower()
    if any(low == name or low.endswith("/" + name) for name in RISK_FILES):
        return True
    if tokens(rel) & (RISK - WEAK):
        return True
    parts = low.split("/")
    if any(p in WEAK for p in parts[:-1]):
        return True
    stem, _, ext = parts[-1].rpartition(".")
    return bool(stem) and stem in WEAK and ext in CODE


FRESH_PLAN = ("PLAN.md was just written after the stop. Show the plan to the user in plain language and wait for "
              "their OK before editing code.")


def has_plan(root, cwd):
    return bool(plan_mtimes(root, cwd))


def plan_mtimes(root, cwd):
    folders = {root, cwd}
    home = os.path.normcase(os.path.realpath(os.path.expanduser("~")))
    folder = os.path.realpath(cwd)
    while True:  # up to the git root, never the home folder or a drive root
        if os.path.normcase(folder) == home or os.path.dirname(folder) == folder:
            break
        folders.add(folder)
        if os.path.lexists(os.path.join(folder, ".git")):
            break
        folder = os.path.dirname(folder)
    folders = [f for f in folders if f and os.path.normcase(os.path.realpath(f)) != home
               and os.path.dirname(os.path.realpath(f)) != os.path.realpath(f)]
    out = []
    for f in folders:
        p = os.path.join(f, "PLAN.md")
        if os.path.isfile(p):
            try:
                out.append(os.stat(p).st_mtime)
            except OSError:
                out.append(0.0)
    return out


def plan_sigs(root, cwd):
    """(path, size, mtime_ns) of every PLAN.md in view: a file identical to the one shown is still unconfirmed."""
    out = []
    for f in sorted({root, cwd}):
        p = os.path.join(f, "PLAN.md")
        try:
            st = os.stat(p)
            out.append([os.path.normcase(p), st.st_size, st.st_mtime_ns])
        except OSError:
            pass
    return out


def transcript_size(path):
    try:
        return os.path.getsize(path) if path else 0
    except OSError:
        return 0


def orchestrated(path, after=-1, pattern=AGENT_B):
    """An orchestrator/architect call (or, with pattern, another call) in the transcript tail at a byte offset > after."""
    if not path:
        return False
    try:
        with open(path, "rb") as f:
            f.seek(0, os.SEEK_END)
            start = max(0, f.tell() - TAIL)
            f.seek(start)
            last = None
            for last in pattern.finditer(f.read()):
                pass
            return last is not None and start + last.start() > after
    except OSError:
        return False


def parent_transcript(path):
    """<proj>/<sid>/subagents/agent-x.jsonl -> <proj>/<sid>.jsonl when it exists, else None."""
    if not isinstance(path, str) or not path:
        return None
    folder = os.path.dirname(os.path.abspath(path))
    if os.path.basename(folder) != "subagents":
        return None
    session = os.path.dirname(folder)
    parent = session + ".jsonl"
    return parent if os.path.isfile(parent) else None


def check(data):
    """The deny directive, or None to allow."""
    tool_input = data.get("tool_input") or {}
    path = tool_input.get("file_path") or tool_input.get("notebook_path")
    if not isinstance(path, str) or not path:
        return None
    cwd = data.get("cwd") or os.getcwd()
    root = os.environ.get("CLAUDE_PROJECT_DIR") or cwd
    full = os.path.realpath(os.path.join(cwd, path))
    try:
        rel = os.path.relpath(full, os.path.realpath(root)).replace("\\", "/")
    except ValueError:
        rel = ""
    if not rel or rel == ".." or rel.startswith("../"):
        rel = os.path.basename(full)  # outside the project: only the file name tells
    name = os.path.basename(full)
    ext = name.rsplit(".", 1)[-1].lower() if "." in name else ""
    if name.lower() in EXEMPT_NAMES or TEST.search(rel) or ext in DOCS:
        return None
    from workbench_modes import DEFAULT
    from workbench_session import active_mode, chosen_default
    strict = active_mode() != DEFAULT  # B and C are work-mode triggers; A holds in every mode
    if ext in CODE and strict:
        owned = plan_owned(root, cwd)
        if owned is not None and not covered(rel, owned):
            return OWN_DENY % rel
    from workbench_state import locked, write_json_atomic
    sp = state_path(data)
    if not sp:
        return None
    with locked(sp):
        state = load(sp)
        if state.get("approved"):
            return None
        denied = state.get("denied") if isinstance(state.get("denied"), list) else []
        files = state.get("turn_files") if isinstance(state.get("turn_files"), list) else []
        key = os.path.normcase(full)
        if ext in CODE and key not in files:
            files.append(key)
        tp = data.get("transcript_path")
        marks = [state[k] for k in ("denied_offset", "arm_offset") if isinstance(state.get(k), int)]
        mark = max(marks, default=-1)
        big = strict and len(files) >= 3 and ext in CODE
        if big and data.get("agent_id") and orchestrated(parent_transcript(tp), state.get("arm_offset", -1)
                                                         if isinstance(state.get("arm_offset"), int) else -1, DISPATCH_B):
            big = False  # an implementer the orchestrator dispatched cannot ask the user
        hits = (["A"] if risky(rel) else []) + (["B"] if big else [])
        kind = hits[0] if hits else None
        state["turn_files"] = files
        if kind:
            ran = orchestrated(tp, mark)
            if not ran and data.get("agent_id"):
                ran = orchestrated(parent_transcript(tp), mark)  # a subagent has its own transcript
            plans = [] if ran else plan_mtimes(root, cwd)
            stamps = [state[k] for k in ("denied_at", "armed_at")
                      if isinstance(state.get(k), (int, float)) and not isinstance(state.get(k), bool)]
            lup = state.get("last_user_prompt_at")  # the router clears pending on every prompt, so also key on this
            lup_ok = isinstance(lup, (int, float)) and not isinstance(lup, bool)
            gate = max(stamps) if stamps else (lup if lup_ok else None)  # never armed: the last user prompt gates
            fresh = (bool(plans) and gate is not None and max(plans) >= gate - 1.0
                     and (state.get("pending") is True or not lup_ok or max(plans) >= lup - 1.0))
            shown = state.get("plan_shown_at")
            sigs = plan_sigs(root, cwd) if plans else []
            unconfirmed = (bool(plans) and isinstance(shown, (int, float)) and not isinstance(shown, bool)
                           and (max(plans) <= shown or (bool(sigs) and sigs == state.get("plan_sigs"))))
            if fresh or unconfirmed:  # the plan came after the stop in the same turn: the user has not seen it yet
                # Only a user "yes" (the router's reset_turn) approves; a "no" or a clock-skewed mtime must not.
                if fresh:
                    state["plan_shown_at"] = max(plans)
                    state["plan_sigs"] = sigs
                state["pending"] = True  # so the user's next "yes" approves it; denied_at stays, or the plan would age out
                write_json_atomic(sp, state)
                return FRESH_PLAN
            if plans or ran:
                state["approved"] = True
                kind = None
            else:
                state.update(denied=denied + ([kind] if kind not in denied else []), pending=True, denied_at=time.time())
                if not data.get("agent_id"):
                    state["denied_offset"] = transcript_size(tp)
                elif parent_transcript(tp):  # a subagent transcript's size is not a main-transcript offset
                    state["denied_offset"] = transcript_size(parent_transcript(tp))
        write_json_atomic(sp, state)  # if it cannot be kept, the computed decision still stands
    return (DIRECTIVE_DEFAULT if chosen_default() else DIRECTIVE) % (WHY[kind] % rel if kind == "A" else WHY[kind]) if kind else None


def main():
    if {"orchestrate", "all"} & set(os.environ.get("WORKBENCH_DISABLED_HOOKS", "").replace(",", " ").split()):
        return 0
    try:
        data = json.loads(sys.stdin.buffer.read())
        why = check(data) if isinstance(data, dict) else None
    except Exception:
        return 0  # fail open
    if why:
        print(json.dumps({"hookSpecificOutput": {
            "hookEventName": "PreToolUse", "permissionDecision": "deny", "permissionDecisionReason": why}}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
