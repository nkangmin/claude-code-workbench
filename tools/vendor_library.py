#!/usr/bin/env python3
"""Copy upstream skills into setup/library/vendor, or check that the copies are still word for word.

  python3 tools/vendor_library.py                   check every copy against setup/library/checksums.json
  python3 tools/vendor_library.py --from DIR        copy again from clones in DIR/<owner>_<repo> and rewrite the checksums

No network: clone the repositories in setup/library/sources.json yourself, at the commit named there. Text that
would be dangerous to hand to a model (hidden Unicode, a download piped into a shell) stops the copy.
"""
import argparse
import hashlib
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

LIBRARY = Path(__file__).resolve().parent.parent / "setup" / "library"
HIDDEN = re.compile("[\u202a-\u202e\u2066-\u2069\U000e0000-\U000e007f]")
PIPED = re.compile(r"(?:curl|wget)\s[^\n|]{0,200}https?://[^\n|]{0,200}\|\s*(?:sudo\s+)?(?:ba|z)?sh\b")


def digest(path):
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def picked(root, spec):
    base = root / spec["base"]
    chosen = {p for pattern in spec["include"] for p in base.glob(pattern) if p.is_file() and not p.is_symlink()}
    dropped = {p for pattern in spec.get("exclude", ()) for p in base.glob(pattern + "/*" if pattern.endswith("**") else pattern)}
    return {p.relative_to(base).as_posix(): p for p in sorted(chosen - dropped)}


def problems(name, text):
    out = []
    if HIDDEN.search(text):
        out.append("%s: hidden direction or tag characters" % name)
    if PIPED.search(text):
        out.append("%s: a download piped into a shell" % name)
    return out


def copy(source, library=LIBRARY):
    sources = json.loads((library / "sources.json").read_text(encoding="utf-8"))["sources"]
    plan, bad = [], []
    for key, spec in sources.items():
        root = source / "_".join(spec["repo"].rstrip("/").split("/")[-2:])
        commit = subprocess.run(["git", "-C", str(root), "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
        if not commit.startswith(spec["commit"]):
            bad.append("%s: clone is at %s, sources.json says %s" % (key, commit[:7] or "?", spec["commit"]))
        found = picked(root, spec)
        if not found:
            bad.append("%s: nothing matched" % key)
        for rel, path in found.items():
            bad += problems(key + "/" + rel, path.read_text(encoding="utf-8", errors="replace"))
            plan.append((path, library / "vendor" / key / rel))
        for rel in spec["license_files"]:
            plan.append((root / rel, library / "vendor" / key / Path(rel).name))
    if bad:
        return bad
    if (library / "vendor").exists():
        shutil.rmtree(library / "vendor")
    for path, target in plan:
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(path.read_bytes().replace(b"\r\n", b"\n"))
    sums = {p.relative_to(library / "vendor").as_posix(): digest(p) for _, p in plan}
    (library / "checksums.json").write_text(json.dumps(dict(sorted(sums.items())), indent=0) + "\n", encoding="utf-8")
    return []


def check(library=LIBRARY):
    want = json.loads((library / "checksums.json").read_text(encoding="utf-8"))
    have = {p.relative_to(library / "vendor").as_posix(): p for p in (library / "vendor").rglob("*")
            if p.is_file() and p.name != ".DS_Store" and "__pycache__" not in p.parts}
    return (["missing: " + n for n in sorted(set(want) - set(have))] + ["not listed: " + n for n in sorted(set(have) - set(want))]
            + ["changed: " + n for n in sorted(set(want) & set(have)) if digest(have[n]) != want[n]])


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--from", dest="source", type=Path)
    args = ap.parse_args(argv)
    bad = copy(args.source) if args.source else check()
    for line in bad:
        print(line)
    print("%d problems" % len(bad) if bad else "ok")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
