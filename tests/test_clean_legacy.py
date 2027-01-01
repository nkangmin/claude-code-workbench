import contextlib
import io
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tools")]
import doctor  # noqa: E402
import install  # noqa: E402

DENY = ["Read(**/.env)"]
PLUGIN = "workbench@claude-code-workbench"


class CleanLegacy(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, self.root)
        (self.root / "hooks").mkdir()
        self.legacy = ["workbench_read_guard.py", "workbench_dispatch.py", "workbench_stop.py"]
        for name in self.legacy + ["mine.py"]:
            (self.root / "hooks" / name).write_text("x", encoding="utf-8")
        cmd = lambda name: {"type": "command", "command": sys.executable, "args": [str(self.root / "hooks" / name)]}
        self.foreign = {"type": "command", "command": "python /elsewhere/hooks/workbench_stop.py"}
        self.put("settings.json", {
            "enabledPlugins": {PLUGIN: True}, "permissions": {"deny": DENY},
            "statusLine": {"type": "command", "command": '"py" "%s"' % (self.root / "hooks" / "workbench_statusline.py")},
            "hooks": {"PreToolUse": [{"matcher": "Read", "hooks": [cmd("workbench_read_guard.py"), cmd("mine.py")]}],
                      "Stop": [{"hooks": [cmd("workbench_stop.py")]}, {"hooks": [self.foreign]}]}})
        self.put("workbench-manifest.json", {"values": [[["statusLine"], {}]], "items": [], "md": None,
                                            "hooks": [cmd("workbench_stop.py")], "files": {n: "h" for n in self.legacy}})

    def put(self, name, data):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(data), encoding="utf-8")

    def get(self, name):
        return json.loads((self.root / name).read_text(encoding="utf-8"))

    def add_plugin(self):
        hooks = self.root / "cache" / "hooks"
        hooks.mkdir(parents=True)
        (hooks / "workbench_guard.py").write_text("x", encoding="utf-8")
        self.put("cache/hooks/hooks.json", {"c": "workbench_dispatch.py pre-bash"})
        self.put("plugins/installed_plugins.json", {"plugins": {PLUGIN: [{"installPath": str(hooks.parent)}]}})

    def run_clean(self, *extra):
        with contextlib.redirect_stdout(io.StringIO()):
            return install.main(["--clean-legacy", "--claude-dir", str(self.root), *extra])

    def test_refuses_without_a_plugin_guard(self):
        before = self.get("settings.json")
        self.assertEqual(self.run_clean("--apply"), 1)
        self.assertEqual(self.get("settings.json"), before)
        self.assertTrue((self.root / "hooks" / "workbench_stop.py").exists())

    def test_dry_run_writes_nothing(self):
        self.add_plugin()
        before = self.get("settings.json")
        self.assertEqual(self.run_clean(), 0)
        self.assertEqual(self.get("settings.json"), before)
        self.assertFalse((self.root / "backups").exists())

    def test_apply_removes_only_our_copies_and_keeps_a_backup(self):
        self.add_plugin()
        self.assertEqual(self.run_clean("--apply"), 0)
        settings = self.get("settings.json")
        self.assertEqual(settings["permissions"]["deny"], DENY)
        self.assertIn("workbench_statusline.py", settings["statusLine"]["command"])  # works beside the plugin
        self.assertEqual([h["args"][0][-7:] for g in settings["hooks"]["PreToolUse"] for h in g["hooks"]], ["mine.py"])
        self.assertEqual(settings["hooks"]["Stop"], [{"hooks": [self.foreign]}])
        self.assertEqual([p.name for p in (self.root / "hooks").iterdir()], ["mine.py"])
        kept = next((self.root / "backups").iterdir())
        self.assertEqual(sorted(p.name for p in (kept / "hooks").iterdir()), sorted(self.legacy))
        record = self.get("workbench-manifest.json")
        self.assertEqual((record["files"], record["hooks"], record["values"]), ({}, [], [[["statusLine"], {}]]))

    def test_doctor_fails_on_old_hooks_beside_the_plugin(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            doctor.main(["--claude-dir", str(self.root), "--project", str(self.root), "--json"])
        found = json.loads(out.getvalue())
        text = json.dumps([i for i in found if i["level"] == "FAIL"])
        self.assertIn("fire twice", text)
        self.assertIn("--clean-legacy", text)


if __name__ == "__main__":
    unittest.main()
