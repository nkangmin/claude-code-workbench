#!/usr/bin/env python3
"""Show the failed tests of a unittest log as GitHub annotations, which are readable without signing in.
  python tools/ci_failures.py tests.log"""
import re
import sys

LIMIT, ROOM = 10, 3500  # GitHub keeps ten annotations per step


def blocks(log):
    """Each FAIL or ERROR part of the log, without the lines that only separate them."""
    log = re.split(r"\n-{70}\nRan \d+ tests?", log.replace("\r\n", "\n"))[0]
    parts = re.split(r"^={70}\n(?=(?:FAIL|ERROR): )", log, flags=re.M)[1:]
    return [re.sub(r"^-{70}\n", "", part, flags=re.M).strip() for part in parts]


def short(block, room=700):
    """The name of the test and the end of its error."""
    head, _, rest = block.partition("\n")
    return block if len(block) <= room else head + "\n... " + rest[-(room - len(head)):]


def annotations(log):
    pages = [""]
    for block in map(short, blocks(log)):
        if pages[-1] and len(pages[-1]) + len(block) > ROOM:
            pages.append("")
        pages[-1] += block + "\n\n"
    if not pages[0]:
        pages = [log[-ROOM:]]
    return ["::error title=Failed tests %d/%d::%s" % (n, len(pages), page.strip().replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A"))
            for n, page in enumerate(pages[:LIMIT], 1)]


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    sys.stdout.reconfigure(encoding="utf-8")
    with open(sys.argv[1], encoding="utf-8", errors="replace") as f:
        print("\n".join(annotations(f.read())))
