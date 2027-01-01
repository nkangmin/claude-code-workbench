#!/usr/bin/env python3
"""Reads the current git change and lists what usually hides a mistake. Read-only; exit 0 clean, 1 findings, 2 no git.

  python3 diff_audit.py [PATH...] [--base REF] [--json]
It looks at added and removed lines only (against HEAD, or REF), and at new untracked files:
  tests    a test deleted, skipped, focused (.only), an assertion removed without a new one, a timeout or tolerance raised
  errors   an exception swallowed, a type or lint check switched off
  leftover debug output, breakpoints, merge markers, TODO in new code
  secrets  a key or password literal (the value is never printed)
  scope    new dependencies, deleted files, a change that is much larger than usual
A finding is a question, not a verdict: fix it or say why it is right."""
import argparse
import json
import re
import subprocess
import sys

I = re.I
LIMIT = 30
TEST = re.compile(r"(?:^|/)(?:tests?|__tests__|spec)/|(?:^|/)test_[^/]*$|_test\.[^/]*$|\.(?:test|spec)\.[^/]*$", I)
CODE = re.compile(r"\.(?:py|jsx?|tsx?|mjs|cjs|go|rs|java|kts?|cs|rb|php|c|h|cc|cpp|hpp|swift|sh|sql|vue|svelte|lua|dart)$", I)
DEPS = re.compile(r"(?:^|/)(?:package\.json|requirements[\w.-]*\.txt|pyproject\.toml|Cargo\.toml|go\.mod|Gemfile|pom\.xml|build\.gradle(?:\.kts)?|composer\.json)$")
ADDED = (
    ("test", "a test is skipped", re.compile(r"@(?:pytest\.mark\.)?(?:skip|xfail)|@unittest\.skip|\bpytest\.skip\(|self\.skipTest\(|\b(?:it|test|describe)\.(?:skip|todo)\b|\bx(?:it|describe)\(|\bt\.Skip\(|#\[ignore|@(?:Ignore|Disabled)\b"), "test"),
    ("test", "only this test runs (.only)", re.compile(r"\b(?:it|test|describe)\.only\b|\bf(?:it|describe)\("), "test"),
    ("test", "an assertion that is always true", re.compile(r"\bassert\s+True\b|assertTrue\(\s*True\s*\)|expect\(true\)\.toBe\(true\)"), "test"),
    ("error", "an exception is swallowed", re.compile(r"except\b[^:]*:\s*(?:pass|\.\.\.|continue)\s*(?:#.*)?$|catch\s*(?:\([^)]*\))?\s*\{\s*\}|\.catch\(\s*\(?\w*\)?\s*=>\s*(?:\{\s*\}|null|undefined)\s*\)"), "code"),
    ("error", "a bare except catches everything", re.compile(r"^\s*except\s*:"), "code"),
    ("error", "a failing command is ignored", re.compile(r"\|\|\s*(?:true|:)\s*$"), "any"),
    ("error", "a type or lint check is switched off", re.compile(r"@ts-(?:ignore|nocheck)|eslint-disable|#\s*type:\s*ignore|#\s*noqa|#\s*pylint:\s*disable|//\s*nolint|@SuppressWarnings|#\[allow\("), "code"),
    ("leftover", "debug output", re.compile(r"^\s*(?:console\.(?:log|debug|dir)\(|debugger\b|breakpoint\(\)|import\s+pdb|pdb\.set_trace|binding\.pry|dbg!\(|var_dump\(|print\(\s*[\"'](?:debug|here|test|xxx|---|===))", I), "source"),
    ("leftover", "a merge marker", re.compile(r"^(?:<{7} |>{7} |={7}$)"), "any"),
    ("leftover", "TODO in new code", re.compile(r"\b(?:TODO|FIXME|XXX|HACK)\b"), "code"),
    ("leftover", "a stub instead of the work", re.compile(r"raise\s+NotImplementedError|throw\s+new\s+Error\(\s*[\"'](?:not implemented|todo)|(?:rest of|existing) (?:the )?(?:code|implementation)(?: here| unchanged)", I), "code"),
    ("secret", "a secret in the text (value not shown)", re.compile(r"\b(?:sk-[\w-]{16,}|ghp_\w{20,}|github_pat_\w{20,}|AKIA[0-9A-Z]{16}|xox[abprs]-[\w-]{10,}|AIza[\w-]{30,})|-----BEGIN [A-Z ]*PRIVATE KEY-----"
     r"|\b\w*(?:password|passwd|secret|api_?key|token)\w*\s*[:=]\s*[\"'](?!\s*[\"'])(?![^\"']*(?:\$\{|%s|<|example|placeholder|changeme|xxx|your))[^\"'\s]{8,}[\"']", I), "any"),
)
ASSERT = re.compile(r"\bassert\b|\bself\.(?:assert|fail)\w*\(|\bexpect\(|\bshould\b|\bt\.(?:Error|Fatal)|assert\w*!\(|\brequire\.\w+\(")
TEST_DEF = re.compile(r"^\s*(?:async\s+)?def\s+test\w*|^\s*(?:it|test)(?:\.each\([^)]*\))?\(|^\s*func\s+Test\w+|^\s*#\[test\]|^\s*@Test\b")
TUNED = re.compile(r"(timeout|retries|retry|tolerance|epsilon|delta|places|threshold|max_\w+|toBeCloseTo)\D{0,12}(\d+(?:\.\d+)?)", I)


def git(*args):
    done = subprocess.run(["git", "-c", "core.quotepath=off", *args], capture_output=True, timeout=60)
    if done.returncode:
        raise OSError(done.stderr.decode("utf-8", "replace").strip()[:200] or "git failed")
    return done.stdout.decode("utf-8", "replace")


def changes(base, paths):
    """{path: {"added": [(line, text)], "removed": [text], "deleted": bool}}"""
    out, path, number = {}, None, 0
    for line in git("diff", "--no-color", "--no-ext-diff", "--unified=0", "--no-renames", base, "--", *paths).split("\n"):
        if line.startswith("diff --git "):
            path = line.split(" b/", 1)[-1]
            out[path] = {"added": [], "removed": [], "deleted": False}
            header = True
        elif path is None:
            continue
        elif line.startswith("@@"):
            number, header = int(re.search(r"\+(\d+)", line).group(1)), False
        elif header:
            out[path]["deleted"] |= line.startswith("deleted file")
        elif line.startswith("+"):
            out[path]["added"].append((number, line[1:]))
            number += 1
        elif line.startswith("-"):
            out[path]["removed"].append(line[1:])
    top = git("rev-parse", "--show-toplevel").strip()
    for name in filter(None, git("ls-files", "--others", "--exclude-standard", "--full-name", "-z", "--", *paths).split("\0")):
        try:
            with open("%s/%s" % (top, name), encoding="utf-8", errors="strict") as f:
                rows = f.read(2_000_000).split("\n")
        except (OSError, UnicodeDecodeError):
            rows = []
        out[name] = {"added": list(enumerate(rows, 1)), "removed": [], "deleted": False}
    return out


def audit(found_changes):
    found = []
    for path, change in found_changes.items():
        test, code = bool(TEST.search(path)), bool(CODE.search(path))
        if change["deleted"]:
            found.append((path, 0, "test" if test else "scope", "the whole file is deleted"))
            continue
        for kind, what, pattern, where in ADDED:
            if (where == "test" and not test) or (where == "code" and not code) or (where == "source" and (test or not code)):
                continue
            for n, text in change["added"]:
                if pattern.search(text):
                    found.append((path, n, kind, what))
        rows = [t for _, t in change["added"]]
        for first, second in zip(change["added"], change["added"][1:]):
            if code and re.match(r"\s*except\b.*:\s*$", first[1]) and re.match(r"\s*(?:pass|\.\.\.)\s*$", second[1]) and second[0] == first[0] + 1:
                found.append((path, first[0], "error", "an exception is swallowed"))
        if test:
            gone, new = sum(bool(TEST_DEF.search(t)) for t in change["removed"]), sum(bool(TEST_DEF.search(t)) for t in rows)
            if gone > new:
                found.append((path, 0, "test", "%d test(s) fewer than before" % (gone - new)))
            gone, new = sum(bool(ASSERT.search(t)) for t in change["removed"]), sum(bool(ASSERT.search(t)) for t in rows)
            if gone > new:
                found.append((path, 0, "test", "%d assertion(s) fewer than before" % (gone - new)))
        before = {m.group(1).lower(): float(m.group(2)) for t in change["removed"] for m in TUNED.finditer(t)}
        for n, text in change["added"]:
            for m in TUNED.finditer(text):
                old = before.get(m.group(1).lower())
                if old is not None and float(m.group(2)) != old and (test or code):
                    found.append((path, n, "test" if test else "error", "%s changed from %g to %s" % (m.group(1), old, m.group(2))))
        if DEPS.search(path) and rows:
            found.append((path, change["added"][0][0], "scope", "dependencies changed: is each one needed and approved?"))
    size = sum(len(c["added"]) + len(c["removed"]) for c in found_changes.values())
    if size > 800:
        found.append(("(all)", 0, "scope", "%d changed lines in %d files: larger than one reviewable change" % (size, len(found_changes))))
    order = ("secret", "test", "error", "leftover", "scope")
    return sorted(dict.fromkeys(found), key=lambda f: (order.index(f[2]), f[0], f[1])), size


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("paths", nargs="*")
    ap.add_argument("--base", default="HEAD")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    try:
        if args.base.startswith("-"):
            raise OSError("bad --base")
        change = changes(args.base, args.paths)
    except (OSError, subprocess.SubprocessError) as error:
        print("diff_audit: needs a git repository with a commit (%s)" % error, file=sys.stderr)
        return 2
    found, size = audit(change)
    if args.json:
        print(json.dumps({"files": len(change), "lines": size, "findings": [dict(zip(("path", "line", "kind", "message"), f)) for f in found[:LIMIT]],
                          "omitted": max(0, len(found) - LIMIT)}, ensure_ascii=False))
    else:
        print("%d files, %d changed lines, %d findings" % (len(change), size, len(found)))
        for path, n, kind, what in found[:LIMIT]:
            print("%s: %s%s %s" % (kind, path, ":%d" % n if n else "", what))
        if len(found) > LIMIT:
            print("... %d more omitted" % (len(found) - LIMIT))
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
