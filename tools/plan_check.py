#!/usr/bin/env python3
"""Check the file ownership of a PLAN.md and print one edit scope line per part.

  python3 tools/plan_check.py [PLAN.md]

Prints "<part>: WORKBENCH_OWNED_FILES=a,b" lines; it sets and runs nothing. Exit 1: two parts that may run
at the same time own the same file (only the collisions are printed). Exit 2: no readable ownership.
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "setup", "hooks"))
import workbench_edit_guard  # noqa: E402
import workbench_ownership  # noqa: E402


def scopes(path):
    """[(part, clean patterns, depends on)]; raises OSError or ValueError when it cannot be trusted."""
    found = workbench_ownership.parts(workbench_ownership.read_plan(path))
    if not found:
        raise ValueError("no part table and no Owned files list")
    out = []
    for name, paths, after in found:
        if not paths:
            raise ValueError("part %r owns no readable path" % name)
        clean = workbench_edit_guard.patterns(paths)  # refuses absolute paths
        if any(".." in p.split("/") for p in clean):
            raise ValueError("part %r has a path with \"..\"" % name)
        out.append((name, list(dict.fromkeys(clean)), after))
    return out


def main(argv):
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    try:
        found = scopes(argv[0] if argv else "PLAN.md")
    except (OSError, ValueError) as error:
        print("plan_check: cannot parse: %s" % error, file=sys.stderr)
        return 2
    clashes = workbench_ownership.collisions(found)
    for one, x, two, y in clashes:
        print("overlap: %s %s <-> %s %s" % (one, x, two, y))
    if clashes:
        return 1
    for name, paths, _ in found:
        print("%s: WORKBENCH_OWNED_FILES=%s" % (name, ",".join(paths)))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
