#!/usr/bin/env python3
"""Copy templates/basic/.claude/{agents,skills} (the source) to setup/{agents,skills}.

Names with non-ASCII letters (the Korean aliases) stay out of setup/: the plugin loader turns them into
"workbench:--", so they would hide each other. install.py --modes installs them from templates/.

  python3 tools/sync_copies.py            same as --check: list differences, exit 1 if any
  python3 tools/sync_copies.py --apply    copy new and changed files
  python3 tools/sync_copies.py --apply --prune   also delete files that exist only in setup/
"""
import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FOLDERS = ("agents", "skills")


def files(base):
    return {p.relative_to(base).as_posix(): p for folder in FOLDERS for p in (base / folder).rglob("*")
            if p.is_file() and "__pycache__" not in p.parts and p.name != ".DS_Store"}


def shipped(source):
    """The source files that belong in the plugin copy."""
    return {name: path for name, path in files(source).items() if name.isascii()}


def diff(source, target):
    """(copy, extra): names missing or different in target, names only in target."""
    have, want = files(target), shipped(source)
    copy = sorted(n for n, p in want.items() if n not in have or p.read_bytes() != have[n].read_bytes())
    return copy, sorted(set(have) - set(want))


def main(argv=None, source=ROOT / "templates" / "basic" / ".claude", target=ROOT / "setup"):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--apply", action="store_true")
    ap.add_argument("--prune", action="store_true", help="with --apply: delete files only in setup/")
    args = ap.parse_args(argv)
    if not files(source):
        print("no source files under %s" % source)
        return 2
    copy, extra = diff(source, target)
    if args.apply:
        for name in copy:
            path = target / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes((source / name).read_bytes())
            print("copied " + name)
        if args.prune:
            for name in extra:
                (target / name).unlink()
                print("deleted " + name)
                folder = (target / name).parent  # an emptied skill folder would still be listed by name
                while folder != target and not any(folder.iterdir()):
                    folder.rmdir()
                    folder = folder.parent
        copy, extra = diff(source, target)
    for name in copy:
        print("differs: " + name)
    for name in extra:
        print("only in setup/: " + name)
    print("out of sync" if copy or extra else "in sync")
    return 1 if copy or extra else 0


if __name__ == "__main__":
    sys.exit(main())
