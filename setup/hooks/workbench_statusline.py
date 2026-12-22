#!/usr/bin/env python3
"""Status line: the five work-mode pills, the active one lit, plus the selected sub-task. Terminal CLI only.
Reads <config>/mode (absent = default) and <config>/workbench-state/active-task.json ({"mode", "path": [...]}).
Each run touches workbench-state/statusline-seen, so it can be checked whether the app calls the status line.
Calls nothing, imports only the standard library."""
import json
import os
import sys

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
        return "default"
    return mode if mode in [p[0] for p in PILLS] else "default"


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


def render(mode, path=()):
    pills, label = [], ""
    for name, text, rgb, mark in PILLS:
        if name == mode:
            label = text
            pills.append("\x1b[1;97;48;2;%sm ● %s %s \x1b[0m" % (rgb, mark, text))
        else:
            pills.append("\x1b[2m %s %s \x1b[0m" % (mark, text))
    crumb = " · " + " > ".join([label] + list(path)) if path else ""
    return " ".join(pills) + crumb


def main():
    try:
        sys.stdin.buffer.read()
        folder = config_dir()
        mode = read_mode(folder)
        line = render(mode, breadcrumb(folder, mode))
        sys.stdout.buffer.write((line + "\n").encode("utf-8"))
        sys.stdout.flush()
        os.makedirs(os.path.join(folder, "workbench-state"), exist_ok=True)
        with open(os.path.join(folder, "workbench-state", "statusline-seen"), "w"):
            pass
    except Exception:  # a status line must never break the session
        pass


if __name__ == "__main__":
    main()
