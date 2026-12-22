"""Daily publish for this repository: commit, scan the whole history, push.

  python3 tools/release.py "what changed"

Uses the scanner in templates/agent-pipeline/scripts/publish.py. Nothing is pushed if the scan hits,
except the reviewed (blob SHA, rule) pairs in ALLOWED.
"""
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.dont_write_bytecode = True
sys.path.insert(0, str(ROOT / "templates" / "agent-pipeline" / "scripts"))
import publish as scanner  # noqa: E402

scanner.ROOT = ROOT

# Reviewed false positives already public on origin/main: fake paths and keys in old test fixtures and in the old
# mods/plugin-gate hook. (blob SHA, rule) only, never the value. A new blob, or another rule on one of these, is reported.
PATH_RULE = "local machine path"
ALLOWED = frozenset({
    ("0d133efc0f786de937cbd3190ddd16720ca7b813", PATH_RULE),
    ("1ebbb04b34ec765fdb0b740ed033575ca3cef051", PATH_RULE),
    ("40ca11ae02a149ebc69c97cef5d728c7594e1ebd", PATH_RULE),
    ("45509a56cb32b60cfdbe11ba7ab4606bdefecfe5", PATH_RULE),
    ("c839dc424704994a795b115a3858f2620b1aeca2", PATH_RULE),
    ("77a178a1c177d1d66689ef55413d5f67fa28ae90", "API key"),
    ("77a178a1c177d1d66689ef55413d5f67fa28ae90", PATH_RULE),
    ("cc08924e6944492e86a2eb53fd8863ca189a4182", "API key"),
    ("cc08924e6944492e86a2eb53fd8863ca189a4182", PATH_RULE),
    ("4b1753dc5f499c7db8f45103014aed1e7dff0068", PATH_RULE),
    ("5003f03ec1f8ec881d8f0394db8709d594f0fba9", PATH_RULE),
    ("71d0c530917536926e55c640f72d46f127ebb76a", PATH_RULE),
    ("c821ec9247899b709e0d3044d4c84c923765559c", PATH_RULE),
    ("dfdf849c6ad88dceb03e427018fbd49583d76924", PATH_RULE),
    ("fc201a6349d81d35835743478c7d7f49a34239d1", PATH_RULE),
    ("7ba17e67ca887dca6856fd370e6e2061a6104bb8", PATH_RULE),
    ("0b4be2ba0deadc6e27f734f8858d2cd44177d562", PATH_RULE),
    ("4810f6631934d3855516e5a828e18ea4aa3110df", PATH_RULE),
    ("c8ec2ceb56dcdc15f05da1deae18df02741822ba", PATH_RULE),
})


def scan() -> list[tuple[str, str]]:
    """scanner.scan_history() minus the findings whose every matching blob is in ALLOWED for that rule."""
    found = scanner.scan_history()
    if not found:
        return []
    blobs: dict[str, list[str]] = {}
    for line in scanner.git("rev-list", "--objects", "HEAD").decode().splitlines():
        sha, _, path = line.partition(" ")
        blobs.setdefault(path, []).append(sha)
    keep = []
    for path, rule in found:
        hits = [sha for sha in blobs.get(path, [])
                if scanner.git("cat-file", "-t", sha).strip() == b"blob"
                and (path, rule) in scanner.findings(path, scanner.git("cat-file", "blob", sha).decode("utf-8", "ignore"))]
        if not hits or any((sha, rule) not in ALLOWED for sha in hits):  # no blob (commit message, file name): keep
            keep.append((path, rule))
    return keep


def main(argv: list[str]) -> int:
    if len(argv) != 1 or not argv[0].strip() or argv[0].startswith("-"):
        print(__doc__)
        return 2
    email = subprocess.run(["git", "-C", str(ROOT), "config", "user.email"], capture_output=True, text=True).stdout.strip()
    if not email.endswith("@users.noreply.github.com"):
        print("This is a public repository, so commit with your GitHub noreply address (GitHub > Settings > Emails):\n"
              f'  git -C "{ROOT}" config user.email "<ID+username@users.noreply.github.com>"')
        return 1
    scanner.git("add", "-A")
    if scanner.git("status", "--porcelain").strip():
        scanner.git("commit", "-m", argv[0])
    else:
        print("No new changes. Pushing any unpushed commits.")
    bad = scan()
    if bad:
        print("Possible sensitive data, nothing was pushed:")
        for path, rule in bad:
            print(f"- {path}: {rule}")
        print("The commit is still local. Remove it from history before publishing (last commit: git reset --soft HEAD~1).")
        return 1
    print("Sensitive data scan passed")
    return subprocess.run(["git", "-C", str(ROOT), "push", "origin", "HEAD"]).returncode


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
