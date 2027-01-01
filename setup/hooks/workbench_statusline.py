#!/usr/bin/env python3
"""Status line: the six work-mode pills, the active one lit, plus the selected sub-task. Terminal CLI only.
Reads <config>/mode (absent = nothing chosen, no pill lit) and <config>/workbench-state/active-task.json ({"mode", "path": [...]}).
Each run touches workbench-state/statusline-seen, so it can be checked whether the app calls the status line.
Labels follow workbench-state/lang.json. Calls nothing."""
import json
import os
import re
import shutil
import sys
import time
import unicodedata

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

WORDS = {"ko": ("해제 대기 %d", "로그인 필요", "인증 D-%d"), "en": ("%d to turn off", "sign in again", "sign-in ends in %dd")}
PILLS = (("default", "Default", "100;116;139", "\u2302"), ("coding", "Coding", "0;190;210", "</>"),
         ("document", "Document", "230;160;20", "\u25a4"), ("data", "Data", "16;170;110", "\u25ae"),
         ("research", "Research", "140;90;230", "\u25ce"),
         ("design", "Design", "236;72;153", "\u2726"))


def config_dir():
    return os.environ.get("CLAUDE_CONFIG_DIR") or os.path.join(os.path.expanduser("~"), ".claude")


def read_mode(folder):
    try:
        with open(os.path.join(folder, "mode"), encoding="utf-8-sig", errors="ignore") as f:
            mode = f.read(200).split("\n")[0].strip().lower()
    except OSError:
        return ""
    return mode if mode in [p[0] for p in PILLS] else ""


def breadcrumb(folder, mode):
    try:
        with open(os.path.join(folder, "workbench-state", "active-task.json"), encoding="utf-8-sig") as f:
            task = json.load(f)
        if task.get("mode") != mode:
            return []
        # strip control characters: the labels end up in a terminal
        return ["".join(c for c in str(s) if c.isprintable())[:30] for s in task.get("path", [])][:3]
    except (OSError, ValueError, AttributeError, TypeError):
        return []


def language(folder):
    """(tag, labels by mode) of the stored language; English when it is unknown. Never looks it up, this runs all the time."""
    try:
        from workbench_lang import labels, normal
        try:
            with open(os.path.join(folder, "workbench-state", "lang.json"), encoding="utf-8-sig") as f:
                stored = json.load(f).get("lang")
        except (OSError, ValueError, AttributeError):
            stored = ""
        tag = normal(os.environ.get("WORKBENCH_LANG")) or normal(stored) or "en"
        return tag, labels(tag)
    except ImportError:
        return "en", {}


def extras(folder, tag="en"):
    """Short warnings: items Default left for the user, and a sign-in that ends soon (auth.json under a day old)."""
    found, words = [], WORDS["ko" if tag == "ko" else "en"]
    state = os.path.join(folder, "workbench-state")
    try:
        with open(os.path.join(state, "default-remaining.json"), encoding="utf-8-sig") as f:
            count = len(json.load(f)["items"])
        if count:
            found.append(words[0] % count)
    except (OSError, ValueError, KeyError, TypeError):
        pass
    try:
        with open(os.path.join(state, "auth.json"), encoding="utf-8-sig") as f:
            auth = json.load(f)
        if time.time() - auth["checkedAt"] < 86400:
            days = auth.get("daysLeft")
            if auth.get("loggedIn") is False:
                found.append(words[1])
            elif isinstance(days, int) and days <= 7:
                found.append(words[2] % max(0, days))
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        pass
    return found


def cells(text):
    """Columns a text takes: colour codes take none, Korean, Japanese and Chinese letters take two."""
    return sum(2 if unicodedata.east_asian_width(c) in "WF" else 1 for c in re.sub("\x1b\\[[0-9;]*m", "", text))


def render(mode, path=(), notes=(), width=0, labels=None):
    pills, label = [], ""
    for name, text, rgb, mark in PILLS:
        text = (labels or {}).get(name, text)
        if name == mode:
            label = text
            pills.append("\x1b[1;97;48;2;%sm ● %s %s \x1b[0m" % (rgb, mark, text))
        else:
            pills.append("\x1b[2m %s %s \x1b[0m" % (mark, text))
    crumb = " · " + " > ".join([label] + list(path)) if path else ""
    line = " ".join(pills)
    tail = "".join(" · " + n for n in notes)
    if width:  # the warnings come first; the breadcrumb is cut, then dropped
        room = width - cells(line) - cells(tail)
        if cells(crumb) > room:
            while crumb and cells(crumb) > room - 1:
                crumb = crumb[:-1]
            crumb = crumb + "…" if len(crumb) > 8 else ""
    return line + crumb + tail


def main():
    try:
        sys.stdin.buffer.read()
        folder = config_dir()
        mode = read_mode(folder)
        tag, labels = language(folder)
        line = render(mode, breadcrumb(folder, mode), extras(folder, tag), shutil.get_terminal_size((120, 24)).columns, labels)
        sys.stdout.buffer.write((line + "\n").encode("utf-8"))
        sys.stdout.flush()
        os.makedirs(os.path.join(folder, "workbench-state"), exist_ok=True)
        with open(os.path.join(folder, "workbench-state", "statusline-seen"), "w"):
            pass
    except Exception:  # a status line must never break the session
        pass


if __name__ == "__main__":
    main()
