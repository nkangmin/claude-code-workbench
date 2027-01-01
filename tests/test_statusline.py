"""Five-mode status line and its install option."""
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "setup" / "hooks"))
import workbench_statusline as line  # noqa: E402

SCRIPT = ROOT / "setup" / "hooks" / "workbench_statusline.py"
INSTALL = ROOT / "install.py"


class Base(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name) / ".claude"
        self.state = self.root / "workbench-state"
        self.root.mkdir()

    def run_py(self, *args, stdin=b""):
        env = dict(os.environ, CLAUDE_CONFIG_DIR=str(self.root), PYTHONUTF8="1")
        return subprocess.run([sys.executable] + [str(a) for a in args], input=stdin, capture_output=True,
                              env=env, timeout=120)

    def put(self, path, value):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(value if isinstance(value, str) else json.dumps(value), encoding="utf-8")


class StatusLineTest(Base):
    def shown(self):
        run = self.run_py(SCRIPT, stdin=b'{"model": {}}')
        self.assertEqual((run.returncode, run.stderr), (0, b""))
        return run.stdout.decode("utf-8")

    def test_six_pills_default_lit_without_a_mode_file(self):
        out = self.shown()
        for label in ("Default", "Coding", "Document", "Data", "Research", "Design"):
            self.assertIn(label, out)
        self.assertIn("● \u2302 Default", out)
        self.assertEqual(out.count("●"), 1)
        self.assertTrue((self.state / "statusline-seen").is_file())

    def test_active_mode_and_breadcrumb(self):
        self.put(self.root / "mode", "data\n")
        self.put(self.state / "active-task.json", {"mode": "data", "path": ["분석·통계", "Python\x1b[31m"]})
        out = self.shown()
        self.assertIn("● \u25ae Data", out)
        self.assertIn("· Data > 분석·통계 > Python[31m", out)

    def test_design_pill_is_lit_in_rose(self):
        self.put(self.root / "mode", "design\n")
        out = self.shown()
        self.assertIn("48;2;236;72;153m \u25cf \u2726 Design", out)
        self.assertEqual(out.count("\u25cf"), 1)

    def test_warnings_fit_the_width_and_the_breadcrumb_gives_way(self):
        self.put(self.state / "default-remaining.json", {"items": [{}, {}]})
        self.put(self.state / "auth.json", {"loggedIn": True, "daysLeft": 3, "checkedAt": time.time()})
        self.assertIn("· 2 to turn off · sign-in ends in 3d", self.shown())
        self.put(self.state / "lang.json", {"lang": "ko"})
        shown = self.shown()
        self.assertIn("· 해제 대기 2 · 인증 D-3", shown)
        self.assertIn("문서", shown)
        path = ["Data", "A very long category name", "A very long task"]
        full = line.cells(line.render("data", width=0))
        for width in (full, full + 20, full + 200):
            self.assertLessEqual(line.cells(line.render("data", path, ["인증 D-3"], width + 12)), width + 12)
        self.put(self.state / "auth.json", {"loggedIn": False, "checkedAt": 0})
        self.assertNotIn("로그인", self.shown())

    def test_bad_state_still_renders(self):
        self.put(self.root / "mode", "nonsense")
        self.put(self.state / "active-task.json", "{broken")
        self.assertIn("● \u2302 Default", self.shown())
        self.assertEqual(line.breadcrumb(str(self.root), "default"), [])


class InstallStatusLineTest(Base):
    def install(self, *extra):
        return self.run_py(INSTALL, "--claude-dir", self.root, *extra)

    def settings(self):
        return json.loads((self.root / "settings.json").read_text(encoding="utf-8"))

    def test_dry_run_apply_and_uninstall(self):
        self.put(self.root / "settings.json", {"env": {"A": "1"}})
        self.assertEqual(self.install("--statusline").returncode, 0)
        self.assertNotIn("statusLine", self.settings())
        run = self.install("--statusline", "--apply")
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertIn("workbench_statusline.py", self.settings()["statusLine"]["command"])
        self.assertNotIn("hooks", self.settings())
        self.assertEqual(self.install("--uninstall").returncode, 0)
        self.assertEqual(self.settings(), {"env": {"A": "1"}})
        self.assertFalse((self.root / "hooks" / "workbench_statusline.py").exists())

    def test_own_status_line_is_kept_unless_replaced_and_comes_back(self):
        mine = {"type": "command", "command": "mine"}
        self.put(self.root / "settings.json", {"statusLine": mine})
        self.assertEqual(self.install("--statusline", "--apply").returncode, 1)
        self.assertEqual(self.settings()["statusLine"], mine)
        self.assertEqual(self.install("--statusline", "--replace-statusline", "--apply").returncode, 0)
        self.assertEqual(self.install("--uninstall").returncode, 0)
        self.assertEqual(self.settings()["statusLine"], mine)


if __name__ == "__main__":
    unittest.main()
