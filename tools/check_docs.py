#!/usr/bin/env python3
"""Checks that the docs still match reality. Read-only.

  python3 tools/check_docs.py              local links + CLI flags (flags only if `claude` is installed)
  python3 tools/check_docs.py --external   also fetch every web link (slow, needs network)

Exit code 1 if a local link is broken, a `claude ... --flag` in the docs is not in
`claude --help` (or `claude mcp add --help`), or, with --external, a web link fails.
"""
import argparse
import os
import re
import shutil
import subprocess
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LINK = re.compile(r"\]\(([^)\s#]+)(#[^)]*)?\)")
FLAG = re.compile(r"(?<![\w-])--[a-z][a-z-]+")


def pages(root=ROOT):
    local = root / "SESSION_NOTES.md"  # a git-excluded scratchpad, not documentation
    return sorted(p for p in [*root.glob("*.md"), *root.glob("docs/**/*.md")] if p != local)


def broken_links(root=ROOT):
    out = []
    for page in pages(root):
        for m in LINK.finditer(page.read_text(encoding="utf-8")):
            target = m.group(1)
            if not re.match(r"[a-z]+:", target) and not (page.parent / target).exists():
                out.append("%s: %s" % (page.relative_to(root), target))
    return out


def doc_flags(root=ROOT):
    """--flags on lines that run `claude` (not install.py or other scripts)."""
    found = {}
    for page in pages(root):
        for line in page.read_text(encoding="utf-8").splitlines():
            for part in re.findall(r"\bclaude\b[^`|;]*", line):
                for flag in FLAG.findall(part):
                    found.setdefault(flag, str(page.relative_to(root)))
    return found


def unknown_flags(root=ROOT):
    claude = shutil.which("claude")
    if not claude:
        return None
    help_text = "".join(subprocess.run([claude, *args, "--help"], capture_output=True, text=True).stdout
                        for args in ([], ["mcp", "add"], ["mcp"], ["plugin", "install"]))
    known = set(FLAG.findall(help_text))
    return ["%s (in %s)" % (f, p) for f, p in sorted(doc_flags(root).items()) if f not in known]


def failed_web_links(root=ROOT):
    urls = sorted({m.group(1) for p in pages(root) for m in LINK.finditer(p.read_text(encoding="utf-8"))
                   if m.group(1).startswith("http")})
    bad, curl = [], shutil.which("curl")
    for url in urls:
        if curl:  # uses the system certificates, which some Python installs lack
            code = subprocess.run([curl, "-sL", "-o", os.devnull, "-w", "%{http_code}", "--max-time", "20",
                                   "-A", "docs-link-check", url], capture_output=True, text=True).stdout
            if not code.startswith(("2", "3")):
                bad.append("%s %s" % (code or "error", url))
            continue
        try:
            req = urllib.request.Request(url, method="GET", headers={"User-Agent": "docs-link-check"})
            with urllib.request.urlopen(req, timeout=15) as r:
                if r.status >= 400:
                    bad.append("%s %s" % (r.status, url))
        except Exception as e:  # noqa: BLE001 - report any failure
            bad.append("%s %s" % (getattr(e, "code", type(e).__name__), url))
    return bad


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--external", action="store_true")
    args = ap.parse_args(argv)
    problems = ["broken link " + x for x in broken_links()]
    flags = unknown_flags()
    if flags is None:
        print("claude not installed: CLI flags not checked")
    else:
        problems += ["flag not in claude --help: " + x for x in flags]
    if args.external:
        problems += ["web link failed: " + x for x in failed_web_links()]
    for p in problems:
        print(p)
    print("ok" if not problems else "%d problem(s)" % len(problems))
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
