"""Five-mode status line, the clickable bar's logic, and the install option. No window is opened."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT / "setup" / "hooks"))
import workbench_dock as dock  # noqa: E402
import workbench_statusline as line  # noqa: E402

SCRIPT = ROOT / "setup" / "hooks" / "workbench_statusline.py"
INSTALL = ROOT / "install.py"
MB = ROOT / "templates" / "basic" / ".claude" / "skills" / "mode-undo" / "mode_backup.py"


class Base(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name) / ".claude"
        self.state = self.root / "workbench-state"
        self.root.mkdir()

    def run_py(self, *args, stdin=b""):
        env = dict(os.environ, CLAUDE_CONFIG_DIR=str(self.root), PYTHONUTF8="1")
        env.pop("WORKBENCH_LANG", None)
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

    def test_five_pills_default_lit_without_a_mode_file(self):
        out = self.shown()
        for label in ("기본", "코딩", "문서", "데이터", "리서치"):
            self.assertIn(label, out)
        self.assertIn("● 기본", out)
        self.assertEqual(out.count("●"), 1)
        self.assertTrue((self.state / "statusline-seen").is_file())

    def test_active_mode_and_breadcrumb(self):
        self.put(self.root / "mode", "data\n")
        self.put(self.state / "active-task.json", {"mode": "data", "path": ["분석·통계", "Python\x1b[31m"]})
        out = self.shown()
        self.assertIn("● 데이터", out)
        self.assertIn("· 데이터 > 분석·통계 > Python[31m", out)

    def test_bad_state_still_renders(self):
        self.put(self.root / "mode", "nonsense")
        self.put(self.state / "active-task.json", "{broken")
        self.assertIn("● 기본", self.shown())
        self.assertEqual(line.breadcrumb(str(self.root), "default"), [])


class DockTest(Base):
    def test_click_records_mode_and_previous_and_never_runs_anything(self):
        self.put(self.root / "mode", "coding\n")
        self.assertEqual(dock.select(self.root, "data"), "/data")
        self.assertEqual(dock.select(self.root, "research"), "/research")
        pending = json.loads((self.state / "pending-picker.json").read_text(encoding="utf-8"))
        self.assertEqual((pending["mode"], pending["previous"], pending["consumed"]), ("research", "coding", False))
        self.assertEqual((self.root / "mode").read_text(), "research\n")

    def test_mode_switch_after_a_click_still_undoes_to_the_earlier_mode(self):
        self.put(self.root / "mode", "coding\n")
        dock.select(self.root, "data")
        sys.path.insert(0, str(MB.parent))
        import mode_backup
        store = mode_backup.Store(self.root, False)
        self.assertEqual((store.mode(), store.mode_before()), ("data", "coding"))
        self.put(self.root / "mode", "document\n")  # changed elsewhere: the click is stale
        self.assertEqual(store.mode_before(), "document")

    def test_default_resets_and_clears_the_click(self):
        dock.select(self.root, "data")
        ok, message = dock.reset_to_default(self.root)
        self.assertTrue(ok, message)
        self.assertEqual((self.root / "mode").read_text(), "default\n")
        self.assertFalse((self.state / "pending-picker.json").exists())

    def test_autostart_writes_and_removes_one_file(self):
        for name in ("a.vbs", "a.plist"):
            target = dock.autostart(True, self.root / "start" / name)
            self.assertIn("workbench_dock.py", target.read_text(encoding="utf-16" if name.endswith("vbs") else "utf-8"))
            dock.autostart(False, target)
            self.assertFalse(target.exists())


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
