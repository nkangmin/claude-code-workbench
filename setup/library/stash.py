#!/usr/bin/env python3
"""Keeps long output out of the conversation: the whole text goes to a local file, only what matters comes back.

  CMD 2>&1 | python3 stash.py put NAME       store it; prints the size, the lines that look like errors, the last 20 lines
  python3 stash.py search NAME WORD...       matching lines with numbers (any word; at most 30), one line of context
  python3 stash.py show NAME A-B             those lines (at most 200)
  python3 stash.py list | stats              what is kept; how many bytes were stored and how many were printed
Files live in <config>/workbench-state/stash, readable by this user only, and go after 14 days. Nothing is sent anywhere.
The command itself stays visible in the shell line, so the command guard still checks it. Exit code of put: 0; use
`set -o pipefail` when the command's own exit code matters. The idea (sandboxed output plus search) is known from
context-mode (github.com/mksglu/context-mode); this is an own implementation that shares no code with it."""
import json
import os
import re
import sys
import time

KEEP, TAIL, MOST = 14 * 86400, 20, 64 * 2 ** 20
BAD = re.compile(r"\b(?:error|errors|fail(?:ed|ure|ures)?|exception|traceback|fatal|panic|denied|warning|not found|undefined)\b|오류|실패|경고", re.I)
CALM = re.compile(r"\b(?:0|no) (?:errors?|failures?|failed|warnings?)\b", re.I)


def folder():
    config = os.environ.get("CLAUDE_CONFIG_DIR") or os.path.join(os.path.expanduser("~"), ".claude")
    return os.path.join(os.environ.get("WORKBENCH_STATE_DIR") or os.path.join(config, "workbench-state"), "stash")


def place(name):
    clean = re.sub(r"[^\w.-]+", "-", name).strip(".-")[:80]
    if not clean:
        raise ValueError("give the output a name")
    return os.path.join(folder(), clean + ".txt")


def cut(line, width=300):
    return line if len(line) <= width else line[:width] + " ...[%d more characters]" % (len(line) - width)


def count(stored, printed):
    path = os.path.join(folder(), "stats.json")
    try:
        with open(path, encoding="utf-8") as f:
            old = json.load(f)
    except (OSError, ValueError):
        old = {}
    new = {"stored": int(old.get("stored", 0)) + stored, "printed": int(old.get("printed", 0)) + printed}
    with open(path, "w", encoding="utf-8") as f:
        json.dump(new, f)


def clean_up():
    for entry in list(os.scandir(folder())):
        if entry.name.endswith(".txt") and entry.is_file(follow_symlinks=False) and time.time() - entry.stat().st_mtime > KEEP:
            os.remove(entry.path)


def put(name):
    path = place(name)
    os.makedirs(folder(), mode=0o700, exist_ok=True)
    clean_up()
    raw = sys.stdin.buffer.read(MOST + 1)
    over = len(raw) > MOST
    raw = raw[:MOST]
    if os.path.islink(path):
        raise ValueError("refusing to write through a link")
    with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "wb") as f:
        f.write(raw)
    lines = raw.decode("utf-8", "replace").splitlines()
    short = os.path.basename(path)[:-4]
    if len(lines) <= 40 and len(raw) <= 4000:
        out = [cut(line) for line in lines]
    else:
        bad = [n for n, line in enumerate(lines, 1) if BAD.search(line) and not CALM.search(line)]
        early = [n for n in bad if n <= len(lines) - TAIL]
        out = ["%d lines, %d bytes, kept as %s%s; %d line(s) look like a problem" % (len(lines), len(raw), short,
                                                                              " (cut at 64 MB)" if over else "", len(bad))]
        out += ["%d: %s" % (n, cut(lines[n - 1])) for n in early[:15]]
        if len(early) > 15:
            out.append("... %d more: search %s error" % (len(early) - 15, short))
        out += ["--- last %d lines" % TAIL] + [cut(line) for line in lines[-TAIL:]]
    text = "\n".join(out)
    count(len(raw), len(text.encode("utf-8")))
    return text


def read(name):
    with open(place(name), encoding="utf-8", errors="replace") as f:
        return f.read().splitlines()


def search(name, words):
    lines, want = read(name), [w.casefold() for w in words]
    if not want:
        raise ValueError("give a word to search for")
    hits = [n for n, line in enumerate(lines) if any(w in line.casefold() for w in want)]
    shown, out = set(), ["%d of %d lines match" % (len(hits), len(lines))]
    for n in hits[:30]:
        for k in range(max(0, n - 1), min(len(lines), n + 2)):
            if k not in shown:
                shown.add(k)
                out.append("%d%s %s" % (k + 1, ":" if k in hits else "-", cut(lines[k])))
    return "\n".join(out)


def show(name, span):
    m = re.fullmatch(r"(\d+)(?:-(\d+))?", span)
    if not m:
        raise ValueError("give a range such as 120-160")
    first = max(1, int(m.group(1)))
    last = min(int(m.group(2) or first), first + 199)
    return "\n".join("%d: %s" % (n, cut(line, 2000)) for n, line in enumerate(read(name)[first - 1:last], first))


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    try:
        if argv[:1] == ["put"] and len(argv) == 2:
            print(put(argv[1]))
        elif argv[:1] == ["search"] and len(argv) > 2:
            print(search(argv[1], argv[2:]))
        elif argv[:1] == ["show"] and len(argv) == 3:
            print(show(argv[1], argv[2]))
        elif argv[:1] == ["list"] and os.path.isdir(folder()):
            for entry in sorted(os.scandir(folder()), key=lambda e: e.name):
                if entry.name.endswith(".txt"):
                    print("%s  %d bytes" % (entry.name[:-4], entry.stat().st_size))
        elif argv[:1] == ["stats"]:
            with open(os.path.join(folder(), "stats.json"), encoding="utf-8") as f:
                n = json.load(f)
            print("%d bytes stored, %d printed (%.1f%% kept out of the conversation)"
                  % (n["stored"], n["printed"], 100 - 100 * n["printed"] / max(1, n["stored"])))
        else:
            print(__doc__)
            return 2
    except FileNotFoundError:
        print("nothing kept under that name; see: stash.py list")
        return 1
    except (ValueError, OSError) as error:
        print("stash: %s" % error)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
