#!/usr/bin/env python3
"""Where the tokens go: by work mode, by agent and by day, with an optional limit. Local logs only, no model calls.

  python3 workbench_usage.py report [--days 7] [--lang ko|en] [--json]
  python3 workbench_usage.py budget 500k|50만|off [--per day|session]      no argument: show the limits
  UserPromptSubmit hook   notes when the work mode changes; with a limit set, says once at 80% and once at 100%

"New" tokens = input + cache writes + output. Re-read tokens (cache reads) are billed far lower, so they stand in their
own column and do not count toward a limit. The mode of a message is the one that was active at its time; work from
before this hook ran is listed as unrecorded. A limit only warns, it never stops anything.
Turn off with WORKBENCH_DISABLED_HOOKS=usage.
"""
import argparse
import datetime
import glob
import json
import os
import re
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

FIELDS = (("input", "input_tokens"), ("write", "cache_creation_input_tokens"), ("output", "output_tokens"),
          ("reread", "cache_read_input_tokens"))
MAIN = "main"
LEVELS = (100, 80)
TAIL = 64 * 2 ** 20  # one prompt never reads more than this from one log
TEXT = {
    "ko": {"mode": "모드", "agent": "에이전트", "day": "날짜", "new": "새 토큰", "out": "그중 출력", "re": "다시 읽은 토큰", "share": "비중",
           MAIN: "본 대화", "?": "기록 없음", "total": "합계", "title": "최근 %d일 토큰 사용량 (이 컴퓨터의 기록만)",
           "foot": "새 토큰 = 입력 + 캐시 저장 + 출력. 다시 읽은 토큰은 훨씬 싸서 따로 적었고 한도에 넣지 않습니다.",
           "none": "이 기간의 기록이 없습니다.", "limit": "한도(%s): %s", "per": {"day": "하루", "session": "대화 하나"}, "off": "없음",
           "warn": "%s 토큰 한도의 %d%%를 썼습니다 (%s / %s)."},
    "en": {"mode": "Mode", "agent": "Agent", "day": "Day", "new": "New", "out": "of it output", "re": "Re-read", "share": "Share",
           MAIN: "main conversation", "?": "unrecorded", "total": "Total", "title": "Tokens, last %d days (logs on this computer only)",
           "foot": "New = input + cache writes + output. Re-read tokens cost far less: listed apart, not counted toward a limit.",
           "none": "No logs in this period.", "limit": "Limit per %s: %s", "per": {"day": "day", "session": "conversation"}, "off": "none",
           "warn": "%s token limit: %d%% used (%s of %s)."},
}


def config_dir():
    return os.environ.get("CLAUDE_CONFIG_DIR") or os.path.join(os.path.expanduser("~"), ".claude")


def load(path):
    try:
        with open(path, encoding="utf-8") as f:
            value = json.load(f)
        return value if isinstance(value, dict) else {}
    except (OSError, ValueError):
        return {}


def file(name):
    from workbench_state import state_dir
    return os.path.join(state_dir(), name)


def amount(text):
    """500000, 500k, 1.5m, 50만, 2천만 as a whole number; None when it is not one."""
    m = re.fullmatch(r"\s*([\d,]+(?:\.\d+)?)\s*(k|m|천만|백만|만|천|억)?\s*(?:토큰|tokens?)?\s*", text, re.I)
    if not m:
        return None
    scale = {"k": 1000, "m": 10 ** 6, "천": 1000, "만": 10 ** 4, "백만": 10 ** 6, "천만": 10 ** 7, "억": 10 ** 8}
    value = round(float(m.group(1).replace(",", "")) * scale.get((m.group(2) or "").lower(), 1))
    return value if value > 0 else None


def stamp(text):
    """Epoch seconds of a log timestamp, or None."""
    try:
        return datetime.datetime.strptime(str(text)[:19], "%Y-%m-%dT%H:%M:%S").replace(tzinfo=datetime.timezone.utc).timestamp()
    except ValueError:
        return None


def day_of(at):
    return datetime.datetime.fromtimestamp(at).strftime("%Y-%m-%d")  # the user's own calendar day


def usage_of(line):
    """(message id, time, {field: tokens}, is sidechain) of one log line, or None."""
    if '"usage"' not in line:
        return None
    try:
        item = json.loads(line)
        message = item["message"]
        usage, at = message["usage"], stamp(item.get("timestamp"))
    except (ValueError, KeyError, TypeError, RecursionError):
        return None
    if item.get("type") != "assistant" or not isinstance(usage, dict) or at is None or message.get("model") == "<synthetic>":
        return None
    row = {n: usage[f] if isinstance(usage.get(f), int) else 0 for n, f in FIELDS}
    return str(message.get("id") or item.get("uuid")), at, row, bool(item.get("isSidechain"))


def new(row):
    return row["input"] + row["write"] + row["output"]


# modes over time

def mode_log():
    rows = []
    try:
        with open(file("mode-log.jsonl"), encoding="utf-8") as f:
            for line in f:
                try:
                    row = json.loads(line)
                    rows.append((float(row["at"]), str(row["mode"])))
                except (ValueError, KeyError, TypeError):
                    pass
    except OSError:
        pass
    return sorted(rows)


def remember_mode(now):
    from workbench_session import active_mode
    mode, rows = active_mode(), mode_log()
    if not rows or rows[-1][1] != mode:
        path = file("mode-log.jsonl")
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "a", encoding="utf-8") as f:
            f.write(json.dumps({"at": round(now, 1), "mode": mode}) + "\n")


def mode_at(rows, at):
    import bisect
    k = bisect.bisect_right(rows, (at, "\uffff"))
    return rows[k - 1][1] if k else "?"


# report

def agent_name(path, names):
    """The type of the subagent that wrote this log: its .meta.json, else what the main log says, else "subagent"."""
    ident = re.sub(r"^agent-", "", os.path.basename(path)[:-6])
    kind = load(path[:-6] + ".meta.json").get("agentType") or names.get(ident) or "subagent"
    return re.sub(r"[^\w:. -]", "", str(kind))[:60] or "subagent"


def launched(item, pending, names):
    """Read agent launches from a main log: tool use id -> type, then agent id -> type."""
    content = (item.get("message") or {}).get("content") if isinstance(item.get("message"), dict) else None
    for block in content if isinstance(content, list) else []:
        if not isinstance(block, dict):
            continue
        given = block.get("input")
        if block.get("type") == "tool_use" and isinstance(given, dict) and given.get("subagent_type"):
            pending[block.get("id")] = str(given["subagent_type"])
        result = item.get("toolUseResult")
        if block.get("type") == "tool_result" and isinstance(result, dict) and block.get("tool_use_id") in pending and result.get("agentId"):
            names[str(result["agentId"])] = pending[block["tool_use_id"]]


def collect(days, now=None):
    """{"mode"|"agent"|"day": {name: {field: tokens}}, "messages": n}"""
    now = time.time() if now is None else now
    first = datetime.datetime.fromtimestamp(now).replace(hour=0, minute=0, second=0, microsecond=0) - datetime.timedelta(days=days - 1)
    since, rows, names, pending, seen = first.timestamp(), mode_log(), {}, {}, {}
    paths = []
    for path in glob.glob(os.path.join(glob.escape(config_dir()), "projects", "**", "*.jsonl"), recursive=True):
        try:
            if os.path.getmtime(path) >= since:
                paths.append((("subagents" in path.replace("\\", "/").split("/")), path))
        except OSError:
            pass
    for sub, path in sorted(paths):  # main logs first: they name the subagents
        who = agent_name(path, names) if sub else MAIN
        try:
            with open(path, encoding="utf-8", errors="ignore") as f:
                for line in f:
                    if not sub and ("subagent_type" in line or "agentId" in line):
                        try:
                            launched(json.loads(line), pending, names)
                        except (ValueError, RecursionError, AttributeError, TypeError):
                            pass
                    found = usage_of(line)
                    if not found or found[1] < since:
                        continue
                    ident, at, row, side = found
                    old = seen.get(ident)
                    if old:  # one reply is logged on several lines, and again when a conversation is resumed
                        old[2] = {n: max(old[2][n], row[n]) for n in row}
                    else:
                        seen[ident] = [at, "subagent" if side and not sub else who, row]
        except OSError:
            continue
    out = {"mode": {}, "agent": {}, "day": {}, "messages": len(seen)}
    for at, who, row in seen.values():
        for group, name in (("mode", mode_at(rows, at)), ("agent", who), ("day", day_of(at))):
            total = out[group].setdefault(name, dict.fromkeys(row, 0))
            for n in row:
                total[n] += row[n]
    return out


def table(group, rows, t):
    whole = sum(map(new, rows.values())) or 1
    order = sorted(rows.items()) if group == "day" else sorted(rows.items(), key=lambda kv: -new(kv[1]))
    out = ["| %s | %s | %s | %s | %s |" % (t[group], t["new"], t["share"], t["out"], t["re"]), "|---|---:|---:|---:|---:|"]
    for name, row in order:
        out.append("| %s | %s | %d%% | %s | %s |" % (t.get(name, name), format(new(row), ","), round(100 * new(row) / whole),
                                                    format(row["output"], ","), format(row["reread"], ",")))
    return "\n".join(out)


def report(data, days, lang):
    t = TEXT[lang]
    if not data["messages"]:
        return t["none"]
    total = sum(map(new, data["day"].values()))
    parts = [t["title"] % days, "%s: %s" % (t["total"], format(total, ","))]
    parts += ["\n" + table(g, data[g], t) for g in ("mode", "agent", "day")]
    return "\n".join(parts + ["", t["foot"], limits_text(lang)])


def limits_text(lang):
    t, set_ = TEXT[lang], load(file("token-limits.json"))
    return ", ".join(t["limit"] % (t["per"][p], format(set_[p], ",") if isinstance(set_.get(p), int) else t["off"]) for p in ("day", "session"))


# limits

def session_logs(transcript):
    return [transcript] + sorted(glob.glob(os.path.join(glob.escape(transcript[:-6]), "subagents", "**", "*.jsonl"), recursive=True))


def advance(state, transcript):
    """Count only what was added to this conversation's logs since the last prompt: {"all": n, "days": {day: n}}"""
    files = state.setdefault("files", {})
    state.setdefault("all", 0)
    days = state.setdefault("days", {})
    for path in session_logs(transcript):
        seen = files.setdefault(path, {"at": 0, "id": "", "counted": 0})
        try:
            size = os.path.getsize(path)
            if size < seen["at"]:  # rewritten: start behind it, never count twice
                seen["at"] = size
            with open(path, "rb") as f:
                f.seek(max(seen["at"], size - TAIL))
                block = f.read()
        except OSError:
            continue
        end = block.rfind(b"\n") + 1  # a half written last line waits for the next prompt
        seen["at"] = max(seen["at"], size - TAIL) + end
        for line in block[:end].decode("utf-8", "ignore").split("\n"):
            found = usage_of(line)
            if not found:
                continue
            ident, at, row, _ = found
            fresh = new(row)
            more = max(0, fresh - seen["counted"]) if ident == seen["id"] else fresh
            seen["counted"] = max(fresh, seen["counted"]) if ident == seen["id"] else fresh
            seen["id"] = ident
            state["all"] += more
            days[day_of(at)] = days.get(day_of(at), 0) + more
    return state


def warning(data, now=None):
    """(note for Claude, line for the user) when a limit passed 80% or 100% since the last time, else None."""
    from workbench_state import locked, state_key, write_json_atomic
    limits = load(file("token-limits.json"))
    limits = {p: limits[p] for p in ("day", "session") if isinstance(limits.get(p), int) and limits[p] > 0}
    key, transcript = state_key(data.get("session_id")), str(data.get("transcript_path") or "")
    if not limits or not key or not transcript.endswith(".jsonl"):
        return None
    today, path = day_of(time.time() if now is None else now), file("usage-%s.json" % key)
    with locked(path):
        state = advance(load(path), transcript)
        write_json_atomic(path, state)
    spent = {"session": state["all"]}
    if "day" in limits:
        spent["day"] = sum(int(load(p).get("days", {}).get(today, 0)) for p in glob.glob(glob.escape(file("")) + "usage-*.json"))
    told_path, lines, worst = file("token-limits-told.json"), [], 0
    import workbench_lang
    lang = workbench_lang.table(workbench_lang.of(str(data.get("prompt") or "")))
    with locked(told_path):
        told = load(told_path)
        told = {k: v for k, v in told.items() if not k.startswith("day:") or k.startswith("day:" + today)}
        for per, limit in limits.items():
            used = 100 * spent[per] // limit
            level = next((n for n in LEVELS if used >= n), 0)
            mark = "%s:%s:%d" % (per, today if per == "day" else key, limit)
            if level > told.get(mark, 0):
                told[mark], worst = level, max(worst, level)
                lines.append(TEXT[lang]["warn"] % (TEXT[lang]["per"][per], used, format(spent[per], ","), format(limit, ",")))
        if lines:
            write_json_atomic(told_path, dict(list(told.items())[-200:]))
    if not lines:
        return None
    advice = ("Ask the user whether to go on before starting subagents or long reads." if worst >= 100 else
              "Work solo where quality allows, read ranges, keep output short; do not skip checks.")
    said = " ".join(lines)
    return "Token limit note: %s Tell the user this in one line. %s" % (said, advice), said


def main():
    if {"usage", "all"} & set(os.environ.get("WORKBENCH_DISABLED_HOOKS", "").replace(",", " ").split()):
        return 0
    try:
        data = json.loads(sys.stdin.buffer.read())
        remember_mode(time.time())
        found = warning(data)
    except Exception:
        return 0
    if found:
        print(json.dumps({"hookSpecificOutput": {"hookEventName": "UserPromptSubmit", "additionalContext": found[0]},
                          "systemMessage": found[1]}))
    return 0


def cli(argv):
    from workbench_state import write_json_atomic
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="what", required=True)
    one = sub.add_parser("report")
    one.add_argument("--days", type=int, default=7)
    one.add_argument("--json", action="store_true")
    two = sub.add_parser("budget")
    two.add_argument("amount", nargs="?")
    two.add_argument("--per", choices=("day", "session"), default="day")
    for p in (one, two):
        p.add_argument("--lang", help="ko, en or another language; default: the stored one")
    args = ap.parse_args(argv)
    import workbench_lang
    args.lang = workbench_lang.table(workbench_lang.normal(args.lang) or workbench_lang.current())
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    if args.what == "report":
        if not 1 <= args.days <= 366:
            ap.error("--days takes 1 to 366")
        data = collect(args.days)
        print(json.dumps(data, ensure_ascii=False) if args.json else report(data, args.days, args.lang))
        return 0
    if args.amount:
        value = None if args.amount.lower() in ("off", "none", "0", "없음", "해제") else amount(args.amount)
        if value is None and args.amount.lower() not in ("off", "none", "0", "없음", "해제"):
            ap.error("give an amount such as 500k, 50만 or off")
        limits = load(file("token-limits.json"))
        limits[args.per] = value
        if not write_json_atomic(file("token-limits.json"), limits):
            print("could not write the limit", file=sys.stderr)
            return 1
    print(limits_text(args.lang))
    return 0


if __name__ == "__main__":
    sys.exit(cli(sys.argv[1:]) if len(sys.argv) > 1 else main())
