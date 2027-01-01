#!/usr/bin/env python3
"""Keeps every version of the session notes. Before SESSION_NOTES.md or PROGRESS.md is written over, the version that is
there goes to .claude/session-notes/<date>_<time>_<name>, whoever wrote it. Nothing in that folder is ever deleted.

  PreToolUse edit hook                     Write, or an edit, on one of those files in the project
  python3 workbench_notes.py save          copy the current notes now (also before a shell command writes them)
  python3 workbench_notes.py list          kept versions, newest first, with their first line
  python3 workbench_notes.py search WORD   lines that hold the word, in all versions and the current notes
  python3 workbench_notes.py show NAME     one version
Any error allows the edit. Turn off with WORKBENCH_DISABLED_HOOKS=notes.
"""
import datetime
import json
import os
import shutil
import sys

NAMES = ("SESSION_NOTES.md", "PROGRESS.md")
FOLDER = os.path.join(".claude", "session-notes")
MOST = 2 * 2 ** 20


def kept(root):
    try:
        return sorted((n for n in os.listdir(os.path.join(root, FOLDER)) if n.endswith(NAMES)), reverse=True)
    except OSError:
        return []


def read(path):
    with open(path, "rb") as f:
        return f.read(MOST + 1)


def keep(path, root):
    """Copy path into the folder unless the same text is there already; the new file's path, or ""."""
    name = os.path.basename(path)
    if os.path.islink(path) or not os.path.isfile(path) or not 0 < os.path.getsize(path) <= MOST:
        return ""
    text, folder = read(path), os.path.join(root, FOLDER)
    if os.path.realpath(folder) != os.path.join(os.path.realpath(root), FOLDER):
        return ""  # a link would put the copy outside the project
    if any(read(os.path.join(folder, old)) == text for old in kept(root) if old.endswith("_" + name)):
        return ""
    when = datetime.datetime.fromtimestamp(os.path.getmtime(path)).strftime("%Y-%m-%d_%H%M%S")
    os.makedirs(folder, exist_ok=True)
    target, n = os.path.join(folder, "%s_%s" % (when, name)), 2
    while os.path.exists(target):
        target, n = os.path.join(folder, "%s-%d_%s" % (when, n, name)), n + 1
    shutil.copyfile(path, target)
    return target


def main():
    if {"notes", "all"} & set(os.environ.get("WORKBENCH_DISABLED_HOOKS", "").replace(",", " ").split()):
        return 0
    try:
        data = json.loads(sys.stdin.buffer.read())
        target = str((data.get("tool_input") or {}).get("file_path") or "")
        cwd = data.get("cwd") or os.getcwd()
        root = os.environ.get("CLAUDE_PROJECT_DIR") or cwd
        path = os.path.join(cwd, target)
        if os.path.basename(path) in NAMES and os.path.realpath(os.path.dirname(path)) == os.path.realpath(root):
            keep(path, root)
    except Exception:  # keeping a copy must never stop the work
        pass
    return 0


def cli(argv):
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    root = os.environ.get("CLAUDE_PROJECT_DIR") or os.getcwd()
    what, rest = argv[0], argv[1:]
    if what == "save":
        made = [t for t in (keep(os.path.join(root, n), root) for n in NAMES) if t]
        print("\n".join("kept " + os.path.relpath(t, root) for t in made) or "nothing new to keep")
        return 0
    files = kept(root)
    if what == "list":
        for name in files[:50]:
            first = next((l.strip("# \t") for l in read(os.path.join(root, FOLDER, name)).decode("utf-8", "replace").splitlines() if l.strip()), "")
            print("%s  %s" % (name, first[:100]))
        print("%d version(s) in %s" % (len(files), FOLDER.replace("\\", "/")))
        return 0
    if what == "show" and rest:
        name = os.path.basename(rest[0])
        if name not in files:
            print("no version named %s; try: list" % name, file=sys.stderr)
            return 1
        print(read(os.path.join(root, FOLDER, name)).decode("utf-8", "replace"))
        return 0
    if what == "search" and rest:
        word, hits = " ".join(rest).casefold(), 0
        for label, path in [(n, os.path.join(root, n)) for n in NAMES] + [(n, os.path.join(root, FOLDER, n)) for n in files]:
            if not os.path.isfile(path):
                continue
            for n, line in enumerate(read(path).decode("utf-8", "replace").splitlines(), 1):
                if word in line.casefold():
                    hits += 1
                    if hits <= 30:
                        print("%s:%d: %s" % (label, n, line.strip()[:240]))
        print("%d line(s)" % hits)
        return 0 if hits else 1
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(cli(sys.argv[1:]) if len(sys.argv) > 1 else main())
