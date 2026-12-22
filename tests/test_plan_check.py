"""workbench_ownership parsing and overlap, and tools/plan_check.py exit codes."""
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.dont_write_bytecode = True
sys.path.insert(0, str(ROOT / "setup" / "hooks"))
import workbench_ownership as own  # noqa: E402

HEAD = "Path aliases: H = `setup/hooks`\n\n| Part | Owned files | Depends |\n|---|---|---|\n"


def check(text):
    with tempfile.TemporaryDirectory() as tmp:
        plan = Path(tmp, "PLAN.md")
        if text is not None:
            plan.write_text(text, encoding="utf-8")
        run = subprocess.run([sys.executable, str(ROOT / "tools" / "plan_check.py"), str(plan)],
                             capture_output=True, timeout=60)
    return run.returncode, run.stdout.decode("utf-8").splitlines(), run.stderr.decode("utf-8")


class Overlap(unittest.TestCase):
    def test_pairs_that_meet(self):
        for a, b in (("a.py", "A.py"), ("src", "src/a/b.py"), ("src/*.py", "src/a*"), ("src/**", "src/x/y.js"),
                     ("**/test_*.py", "tests/test_a.py"), ("a/*/c.py", "a/b/*.py"), ("t/x_?.py", "t/x_[0-9].py")):
            self.assertTrue(own.overlap(a, b), (a, b))
            self.assertTrue(own.overlap(b, a), (b, a))

    def test_pairs_that_do_not(self):
        for a, b in (("a.py", "b.py"), ("src/*", "src/a/b.py"), ("src/*.py", "src/*.js"), ("src", "src2/a.py"),
                     ("tests/test_a*.py", "tests/test_b*.py")):
            self.assertFalse(own.overlap(a, b), (a, b))
            self.assertFalse(own.overlap(b, a), (b, a))

    def test_lockfile_goes_with_its_manifest(self):
        parts = [("A", ["web/package.json"], set()), ("B", ["web/package-lock.json"], set())]
        self.assertEqual(own.collisions(parts), [("A", "web/package.json", "B", "web/package-lock.json")])
        parts[1] = ("B", ["api/package-lock.json"], set())
        self.assertEqual(own.collisions(parts), [])

    def test_dot_folders_keep_their_dot(self):
        self.assertEqual(own.owned_items(".github/a.py, ./b.py"), [".github/a.py", "b.py"])

    def test_globs_keep_their_star_and_braces_expand(self):
        self.assertEqual(own.owned_items("*.py, **bold.md**; **/x.py, src/**, `**a/b.py**`"),
                         ["*.py", "bold.md", "**/x.py", "src/**", "a/b.py"])
        self.assertEqual(own.owned_items("src/{a,b}.py, lib/{c, d}.js"), ["src/a.py", "src/b.py", "lib/c.js", "lib/d.js"])
        self.assertEqual(own.owned_items("src/: {a,b}.py"), ["src/a.py", "src/b.py"])

    def test_plan_owned_is_the_union_of_all_lists(self):
        with tempfile.TemporaryDirectory() as tmp:
            Path(tmp, "PLAN.md").write_text("## one\nOwned files:\n- a.py\n\n## two\nOwned files: b.py, a.py\n",
                                            encoding="utf-8")
            self.assertEqual(own.plan_owned(tmp, tmp), ["a.py", "b.py"])


class PlanCheck(unittest.TestCase):
    def test_scope_lines(self):
        code, out, _ = check(HEAD + "| P1 | `H/{a,b}.py`, tests (prose) | none (before P2) |\n| P2 | `c.py` | P1 |\n")
        self.assertEqual(code, 0)
        self.assertEqual(out, ["P1: WORKBENCH_OWNED_FILES=setup/hooks/a.py,setup/hooks/b.py",
                               "P2: WORKBENCH_OWNED_FILES=c.py"])

    def test_parallel_overlap_is_exit_1_with_the_collision_only(self):
        code, out, _ = check(HEAD + "| P1 | `src/*.py` |  |\n| P2 | `src/a.py`, `d.py` |  |\n")
        self.assertEqual((code, out), (1, ["overlap: P1 src/*.py <-> P2 src/a.py"]))

    def test_ordered_parts_may_share_a_file(self):
        rows = "| P1 | `a.py` |  |\n| P2 | `b.py` | P1 |\n| P3 | `a.py` | P2 |\n| P4 | `b.py` | all |\n"
        self.assertEqual(check(HEAD + rows)[0], 0)

    def test_owned_lists_per_part(self):
        text = "## one\nOwned files:\n- a.py\n\n## two\nOwned files: a.py\n"
        code, out, _ = check(text)
        self.assertEqual((code, out), (1, ["overlap: one a.py <-> two a.py"]))

    def test_unparseable_is_exit_2(self):
        for text in (None, "# PLAN\n- do things\n", HEAD + "| P1 | prose only |  |\n", HEAD + "| P1 | `a.py` |\n",
                     HEAD + "| P1 | `a.py,b.py` |  |\n", HEAD + "| P1 | `a;rm.py` |  |\n",
                     HEAD + "| P1 | `/etc/x.py` |  |\n", HEAD + "| P1 | `../x.py` |  |\n"):
            code, out, err = check(text)
            self.assertEqual((code, out), (2, []), text)
            self.assertIn("plan_check: cannot parse", err)


if __name__ == "__main__":
    unittest.main()
