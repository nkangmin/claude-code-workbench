#!/usr/bin/env python3
"""Status line: the five work-mode pills, the active one lit, plus the selected sub-task. Terminal CLI only.
Reads <config>/mode (absent = default) and <config>/workbench-state/active-task.json ({"mode", "path": [...]}).
Each run touches workbench-state/statusline-seen, so it can be checked whether the app calls the status line.
Calls nothing, imports only the standard library."""
import json
import os
import sys

PILLS = (("default", "기본", "Default", "100;116;139"), ("coding", "코딩", "Code", "0;190;210"),
         ("document", "문서", "Docs", "230;160;20"), ("data", "데이터", "Data", "16;170;110"),
         ("research", "리서치", "Research", "140;90;230"))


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


def render(mode, path=(), lang="ko"):
    pills, label = [], ""
    for name, ko, en, rgb in PILLS:
        text = ko if lang == "ko" else en
        if name == mode:
            label = text
            pills.append("\x1b[1;97;48;2;%sm ● %s \x1b[0m" % (rgb, text))
        else:
            pills.append("\x1b[2m %s \x1b[0m" % text)
    crumb = " · " + " > ".join([label] + list(path)) if path else ""
    return " ".join(pills) + crumb


def main():
    try:
        sys.stdin.buffer.read()
        folder = config_dir()
        mode = read_mode(folder)
        line = render(mode, breadcrumb(folder, mode), "en" if os.environ.get("WORKBENCH_LANG") == "en" else "ko")
        sys.stdout.buffer.write((line + "\n").encode("utf-8"))
        sys.stdout.flush()
        os.makedirs(os.path.join(folder, "workbench-state"), exist_ok=True)
        with open(os.path.join(folder, "workbench-state", "statusline-seen"), "w"):
            pass
    except Exception:  # a status line must never break the session
        pass


if __name__ == "__main__":
    main()
