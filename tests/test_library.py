"""The library: upstream texts are word for word, every pointer resolves, and the helper tools work."""
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LIB = ROOT / "setup" / "library"
SKILLS = ROOT / "setup" / "skills"
sys.path.insert(0, str(LIB))
import playbook  # noqa: E402

NO_PYC = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")


def run(script, *args, **kw):
    return subprocess.run([sys.executable, str(script), *map(str, args)], capture_output=True, timeout=60,
                          env=kw.pop("env", NO_PYC), **kw)


class Library(unittest.TestCase):
    def test_copies_are_word_for_word_and_clean(self):
        out = run(ROOT / "tools" / "vendor_library.py")
        self.assertEqual((out.returncode, out.stdout.decode().strip()), (0, "ok"))

    def test_every_source_has_a_license_file(self):
        for key in json.loads((LIB / "sources.json").read_text(encoding="utf-8"))["sources"]:
            if key == "karpathy":  # MIT is stated in its README and plugin.json; it ships no LICENSE file
                continue
            files = [p.name for p in (LIB / "vendor" / key).iterdir()]
            self.assertTrue([n for n in files if re.match(r"(?i)license|readme|plugin\.json", n)], key)

    def test_every_pointer_resolves(self):
        ups = playbook.upstream()
        for mode in playbook.MODES:
            for name, text in playbook.sections(mode).items():
                for line in re.findall(r"Deeper:(.*)", text):
                    for ident in re.findall(r"[\w-]+:[\w-]+", line):
                        self.assertIsNotNone(playbook.resolve(ident, ups)[0], "%s:%s -> %s" % (mode, name, ident))
                for script in re.findall(r"`([a-z_]+\.py)\b", text):
                    self.assertIn(script, playbook.scripts(text), "%s:%s names a missing script" % (mode, name))

    def test_the_flow_names_only_playbooks_that_exist(self):
        sys.path.insert(0, str(ROOT / "setup" / "hooks"))
        import workbench_flow
        for mode, rows in workbench_flow.INTENTS.items():
            for intent, _, _ in rows:
                self.assertIn(intent, playbook.sections(mode), mode)

    def test_unknown_name_fails(self):
        self.assertEqual(run(LIB / "playbook.py", "show", "data:nope").returncode, 1)

    def test_rules_copy_holds_all_eight_parts(self):
        text = run(LIB / "playbook.py", "show", "rules").stdout.decode("utf-8")
        for n in range(1, 9):
            self.assertRegex(text, r"(?m)^## %d\. " % n)


class Tools(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)

    def test_stash_keeps_everything_and_prints_little(self):
        env = dict(NO_PYC, WORKBENCH_STATE_DIR=str(self.dir))
        text = "\n".join("line %d" % n for n in range(5000)) + "\nERROR: boom at 7\nend\n"
        out = run(LIB / "stash.py", "put", "big", input=text.encode(), env=env)
        self.assertIn(b"ERROR: boom", out.stdout)
        self.assertLess(len(out.stdout), len(text) / 10)
        self.assertEqual((self.dir / "stash" / "big.txt").read_text(), text)
        self.assertIn(b"line 4321", run(LIB / "stash.py", "search", "big", "4321", env=env).stdout)
        self.assertNotEqual(run(LIB / "stash.py", "put", "../..", input=b"x", env=env).returncode, 0)

    def test_compare_finds_lost_rows(self):
        a, b = self.dir / "a.csv", self.dir / "b.csv"
        a.write_text("id,won\n1,10\n2,20\n3,30\n")
        b.write_text("id,won\n1,10\n3,30\n")
        tool = SKILLS / "data" / "data_profile.py"
        self.assertEqual(run(tool, "--compare", a, a, "--key", "id", "--sum", "won").returncode, 0)
        self.assertNotEqual(run(tool, "--compare", a, b, "--key", "id", "--sum", "won").returncode, 0)

    def test_diff_audit_flags_a_skipped_test(self):
        git = lambda *a: subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *a], cwd=self.dir, check=True, capture_output=True)
        git("init", "-q")
        path = self.dir / "test_a.py"
        path.write_text("def test_a():\n    assert 1 == 1\n")
        git("add", ".")
        git("commit", "-qm", "a")
        self.assertEqual(run(SKILLS / "coding" / "diff_audit.py", cwd=self.dir).returncode, 0)
        path.write_text("import pytest\n@pytest.mark.skip\ndef test_a():\n    pass\n")
        self.assertNotEqual(run(SKILLS / "coding" / "diff_audit.py", cwd=self.dir).returncode, 0)


if __name__ == "__main__":
    unittest.main()
