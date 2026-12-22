#!/usr/bin/env python3
"""UserPromptSubmit hook: short guidance about context size as the session grows.

Everything in the main context is read again on every later turn, so a long session
pays for old tool output and long edits over and over. Above FIRST tokens, and again
at every STEP more, this adds one note before Claude reads the prompt. The advice gets
firmer by tier: delegate and trim, then /compact or a handoff, then stop and hand off.
The size comes from the last main-session reply's usage in the transcript.

Above FIRST the note also gives N*, an estimated number of replies between resets
(workbench_math.optimal_reset_turns, growth measured in this session). From ROT_FIRST
up to FIRST, one early warning when much of the context is noise: noise is the text
of failed tool results and of results over BIG_RESULT characters, signal is the text
of the other tool results. Three or more failures in a row get different advice: a
summary would carry the wrong attempts over, so start fresh instead of /compact.
"""
import json
import os
import sys

from workbench_math import context_health, cumulative_cost, optimal_reset_turns
from workbench_state import state_dir, state_key


def _number(name, default):
    try:
        return max(1, int(os.environ.get(name, default)))
    except ValueError:
        return default


FIRST = _number("WORKBENCH_CONTEXT_FIRST", 100000)
STEP = _number("WORKBENCH_CONTEXT_STEP", 50000)
# H, the cost of one handoff in context tokens reread: about 60k fresh-token units (write the note,
# reload the base context, open files again) divided by the cache-read price of 0.1. An assumption.
HANDOFF_COST = _number("WORKBENCH_HANDOFF_COST", 600000)
ROT_FIRST = 40000
BIG_RESULT = 8000  # characters; a tool result longer than this counts as noise


def context_tokens(lines):
    """Prompt size of the last main-session assistant reply, or 0."""
    size = 0
    for line in lines:
        if '"usage"' not in line and '"compact_boundary"' not in line:
            continue
        try:
            entry = json.loads(line)
        except ValueError:
            continue
        if entry.get("subtype") == "compact_boundary" and not entry.get("isSidechain"):
            size = 0  # the sizes before /compact no longer apply
            continue
        usage = (entry.get("message") or {}).get("usage")
        if entry.get("isSidechain") or not isinstance(usage, dict):
            continue
        total = sum(usage.get(k) or 0 for k in ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens"))
        if total:  # replies after an interrupt or API error report 0; keep the last real size
            size = total
    return size


def _text(content):
    if isinstance(content, str):
        return content
    if not isinstance(content, list):
        return ""
    return "".join(b["text"] for b in content if isinstance(b, dict) and isinstance(b.get("text"), str))


def session_stats(items):
    """Counts over the parsed lines of one session log, main session only.

    signal, noise, fail_streak and repeats describe the context since the last compaction; the rest
    covers all the lines. A repeat is a Read of the same path, offset and limit with no edit between.
    """
    out = dict.fromkeys(("turns", "cumulative", "once", "signal", "noise", "fail_streak", "repeats",
                         "total_signal", "total_noise", "results", "reads", "dup_reads", "dup_chars"), 0)
    out["growth"] = []
    sizes, seen, uses, replies, duplicates = [], set(), {}, set(), set()

    def close():  # one stretch between resets: what it cost against reading each piece once
        if sizes:
            deltas = [0] + [max(0, b - a) for a, b in zip(sizes, sizes[1:])]
            out["cumulative"] += cumulative_cost(sizes[0], deltas)
            out["once"] += sizes[0] + sum(deltas)
        del sizes[:]

    def reset():
        close()
        seen.clear()
        out["signal"] = out["noise"] = out["repeats"] = 0

    for item in items:
        if not isinstance(item, dict) or item.get("isSidechain"):
            continue
        if item.get("type") == "system" and item.get("subtype") == "compact_boundary":
            reset()
            continue
        message = item.get("message")
        if not isinstance(message, dict):
            continue
        usage = message.get("usage")
        if isinstance(usage, dict):
            size = sum(v for v in (usage.get(k) for k in (
                "input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens")) if isinstance(v, int))
            key = str(message.get("id") or item.get("uuid") or len(replies))
            if size > 0 and key not in replies:  # one reply spans several lines
                replies.add(key)
                out["turns"] += 1
                if sizes and size < 0.7 * sizes[-1]:
                    close()  # cleared or compacted without a boundary line
                if sizes:  # shrinking replies count as zero growth, not as nothing
                    out["growth"].append(max(0, size - sizes[-1]))
                sizes.append(size)
        content = message.get("content")
        for block in content if isinstance(content, list) else []:
            if not isinstance(block, dict):
                continue
            if block.get("type") == "tool_use":
                tool_input = block.get("input") if isinstance(block.get("input"), dict) else {}
                name, path = block.get("name"), str(tool_input.get("file_path") or "")
                if name in ("Edit", "Write", "MultiEdit"):
                    seen.difference_update([k for k in seen if k[0] == path])
                elif name == "Read" and path:
                    out["reads"] += 1
                    wanted = (path, str(tool_input.get("offset")), str(tool_input.get("limit")))
                    uses[str(block.get("id"))] = wanted
            elif block.get("type") == "tool_result":
                text = _text(block.get("content"))
                if "doesn't want to proceed" in text:
                    continue
                failed = block.get("is_error") is True
                kind = "noise" if failed or len(text) > BIG_RESULT else "signal"
                out["results"] += 1
                out[kind] += len(text)
                out["total_" + kind] += len(text)
                out["fail_streak"] = out["fail_streak"] + 1 if failed else 0
                wanted = uses.pop(str(block.get("tool_use_id")), None)
                if wanted and not failed:  # only a read that returned something can be repeated
                    if wanted in seen:
                        out["repeats"] += 1
                        out["dup_reads"] += 1
                        out["dup_chars"] += len(text)
                    seen.add(wanted)
    close()
    return out


def growth_rate(stats):
    """g: mean context-token increase per reply that added something, or 0."""
    return sum(stats["growth"]) / len(stats["growth"]) if stats["growth"] else 0


def rot_note(size, stats, prompt):
    """(note for Claude, line for the user) below FIRST when the context is mostly noise, or None."""
    if not ROT_FIRST <= size < FIRST:
        return None
    health = context_health(stats["signal"], stats["noise"], stats["fail_streak"], stats["repeats"])
    if not health["rot_warning"]:
        return None
    k = size // 1000
    korean = any("\uac00" <= c <= "\ud7a3" for c in prompt)
    stuck = stats["fail_streak"] >= 3
    text = ("Context ~%dk tokens and noisy (%.0f dB SNR, %d failures in a row, %d repeat reads). %s Tell the user in "
            "their language."
            % (k, health["snr_db"], stats["fail_streak"], stats["repeats"],
               "Not /compact: ask the user to /handoff then /clear, or use a fresh debugger subagent." if stuck else
               "Ask the user to /compact, or give bulky output to a subagent."))
    if stuck:
        said = ("대화(약 %dk 토큰)에서 실패가 이어집니다. /compact 말고 /handoff 다음 /clear 를 권합니다." if korean else
                "Failures keep repeating (about %dk tokens). Not /compact: run /handoff, then /clear.")
    else:
        said = ("대화(약 %dk 토큰)에 긴 결과가 쌓였습니다. /compact 를 권합니다." if korean else
                "This conversation (about %dk tokens) is filling with bulky output. Consider /compact.")
    return text, said % k


# (note for Claude, Korean line, English line); tiers are FIRST, FIRST+STEP, FIRST+2*STEP and up.
TIERS = (
    ("Split the work: give wide searches and bulky writes (docs, many files) to a subagent, read ranges, keep "
     "command output short. If this prompt starts a different task, tell the user to run /handoff, then /clear.",
     "다른 작업이면 /handoff 다음 /clear, 같은 작업이면 /compact 를 쓰세요.",
     "New task: /handoff, then /clear. Same task: /compact."),
    ("Delegate any further reading of more than a few files to a subagent. At the next finished step ask the user "
     "to run /compact (same task) or /handoff, then /clear (new task).",
     "지금 단계가 끝나면 같은 작업은 /compact, 새 작업은 /handoff 다음 /clear 를 하세요.",
     "After this step: /compact for the same task, or /handoff then /clear for a new one."),
    ("Do not start large work in this context. Finish the current step, then tell the user: what is done and what "
     "is left (2 lines), run /handoff, then /clear, then say 'Read SESSION_NOTES.md and continue'.",
     "너무 큽니다. 지금 /handoff 다음 /clear 를 하고 'SESSION_NOTES.md 읽고 계속해'라고 하세요.",
     "Too large. Run /handoff now, then /clear, then say 'Read SESSION_NOTES.md and continue'."),
)


def tier(size):
    return TIERS[max(0, min(len(TIERS) - 1, (size - FIRST) // STEP))]


def note(size, reported, growth=0):
    """(text or None, new reported level). Speaks once per level: FIRST, FIRST+STEP, ..."""
    if size < FIRST:
        return None, 0  # after /clear or compaction the levels start over
    level = FIRST + (size - FIRST) // STEP * STEP
    if level <= reported:
        return None, reported
    text = ("Context ~%dk tokens; every turn rereads it. %s Tell the user in their language." % (size // 1000, tier(size)[0]))
    if growth:
        text += " ~+%.1fk/reply; reset about every %d replies." % (
            growth / 1000, optimal_reset_turns(HANDOFF_COST, growth))
    return text, level


def rot_state(path, size, spoken_now):
    """Keeps the largest size since the early warning; forgets it once the context has shrunk."""
    try:
        with open(path) as f:
            peak = int(f.read())
    except (OSError, ValueError):
        peak = 0
    if peak and (size < ROT_FIRST or size < 0.75 * peak):
        os.remove(path)
        peak = 0
    if peak or spoken_now:
        with open(path, "w") as f:
            f.write(str(max(peak, size)))
    return peak


def user_message(size, prompt):
    """One line shown to the user, in Korean when the prompt is Korean."""
    k = size // 1000
    if any("\uac00" <= c <= "\ud7a3" for c in prompt):
        return "대화가 약 %dk 토큰입니다. %s" % (k, tier(size)[1])
    return "This conversation is about %dk tokens. %s" % (k, tier(size)[2])


def main():
    if {"context", "all"} & set(os.environ.get("WORKBENCH_DISABLED_HOOKS", "").replace(",", " ").split()):
        return 0
    try:
        from workbench_session import chosen_default
        if chosen_default():  # like a fresh install: no advice
            return 0
        data = json.loads(sys.stdin.buffer.read())
        session = state_key(data.get("session_id"))
        if not session:
            return 0
        with open(data["transcript_path"], encoding="utf-8", errors="ignore") as f:
            f.seek(max(0, os.fstat(f.fileno()).st_size - 4_000_000))  # the tail is enough
            lines = f.readlines()
        size = context_tokens(lines)
        items = []
        for line in lines:
            try:
                items.append(json.loads(line))
            except (ValueError, RecursionError):
                pass
        stats = session_stats(items)
        prompt = str(data.get("prompt") or "")
        folder = state_dir()
        os.makedirs(folder, mode=0o700, exist_ok=True)  # per user, not a shared /tmp
        state = os.path.join(folder, "context-" + session)
        try:
            reported = int(open(state).read())
        except (OSError, ValueError):
            reported = 0
        text, level = note(size, reported, growth_rate(stats))
        if level != reported:
            with open(state, "w") as f:
                f.write(str(level))
        said = user_message(size, prompt) if text else None
        rot_path = os.path.join(folder, "rot-" + session)
        warning = rot_note(size, stats, prompt)
        if rot_state(rot_path, size, False):
            warning = None  # already said, and the context has not shrunk since
        if warning:
            rot_state(rot_path, size, True)
            text, said = warning
    except Exception:
        return 0
    if text:
        print(json.dumps({"hookSpecificOutput": {"hookEventName": "UserPromptSubmit", "additionalContext": text},
                          "systemMessage": said}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
