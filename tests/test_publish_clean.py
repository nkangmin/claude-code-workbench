"""The publish scan stays quiet on the current files, and release.py's allowlist skips exact pairs only."""
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.dont_write_bytecode = True
sys.path.insert(0, str(ROOT / "tools"))
import release  # noqa: E402

scanner = release.scanner
KEY = "sk-" + "x" * 20  # fake values, built at run time so this file does not match the rules
HOME = "/home/" + "someone"


class CurrentFiles(unittest.TestCase):
    def test_no_rule_matches_tracked_or_new_files(self):
        names = subprocess.run(["git", "-C", str(ROOT), "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
                               check=True, capture_output=True).stdout.decode("utf-8").split("\0")
        bad = [hit for name in names if name and (ROOT / name).is_file()
               for hit in scanner.findings(name, (ROOT / name).read_bytes().decode("utf-8", "ignore"))]
        self.assertEqual(bad, [])


class Allowlist(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.repo = Path(temp.name)
        patch = mock.patch.object(scanner, "ROOT", self.repo)
        patch.start()
        self.addCleanup(patch.stop)
        env = mock.patch.dict(os.environ, GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1")
        env.start()
        self.addCleanup(env.stop)
        scanner.git("init", "-q")

    def commit(self, text, message="c"):
        (self.repo / "a.txt").write_text(text, encoding="utf-8")
        scanner.git("add", "-A")
        scanner.git("-c", "user.name=t", "-c", "user.email=t@users.noreply.github.com", "commit", "-qm", message)
        return scanner.git("rev-parse", "HEAD:a.txt").decode().strip()

    def scan(self, *allowed):
        with mock.patch.object(release, "ALLOWED", frozenset(allowed)):
            return release.scan()

    def test_only_the_exact_pair_is_skipped(self):
        path_rule, key_rule = ("a.txt", "local machine path"), ("a.txt", "API key")
        old = self.commit(HOME + " " + KEY)
        self.assertEqual(self.scan(), [key_rule, path_rule])
        self.assertEqual(self.scan((old, "local machine path")), [key_rule])
        both = ((old, "local machine path"), (old, "API key"))
        self.assertEqual(self.scan(*both), [])
        self.commit(HOME + " changed")  # a new blob at the same path is not covered
        self.assertEqual(self.scan(*both), [path_rule])

    def test_commit_message_is_never_skipped(self):
        blob = self.commit("clean", "by someone@" + "gmail.com")
        self.assertEqual(self.scan((blob, "personal email")), [("commit author/message", "personal email")])


if __name__ == "__main__":
    unittest.main()
