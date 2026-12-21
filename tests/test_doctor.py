import contextlib
import io
import json
import re
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))
import doctor  # noqa: E402
import install  # noqa: E402


def put(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(data if isinstance(data, str) else json.dumps(data), encoding="utf-8")


def snapshot(folder):
    return {str(p): (p.stat().st_mtime_ns, p.read_bytes() if p.is_file() else None) for p in folder.rglob("*")}


class Doctor(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.temp, True)
        base = Path(self.temp).resolve()
        self.claude, self.project = base / "claude", base / "project"
        self.claude.mkdir()
        self.project.mkdir()

    def run_doctor(self, *extra):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = doctor.main(["--claude-dir", str(self.claude), "--project", str(self.project), "--json", *extra])
        return code, json.loads(out.getvalue()), out.getvalue()

    def lines(self, level):
        return " | ".join(i["message"] for i in self.run_doctor()[1] if i["level"] == level)

    def install(self):
        with contextlib.redirect_stdout(io.StringIO()):
            install.main(["--apply", "--claude-dir", str(self.claude)])

    def settings(self, change):
        path = self.claude / "settings.json"
        data = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
        data.update(change)
        put(path, data)

    def git(self, *args):
        subprocess.run(["git", "-C", str(self.project), *args], check=True, capture_output=True)

    def test_duplicate_handlers_from_two_interpreters_fail(self):
        self.install()
        path = self.claude / "settings.json"
        data = json.loads(path.read_text(encoding="utf-8"))
        group = data["hooks"]["PreToolUse"][0]
        copy = json.loads(json.dumps(group))
        copy["hooks"][0]["command"] = re.sub(r'^("[^"]*"|\S+)', "/fake/venv/python", copy["hooks"][0]["command"])
        data["hooks"]["PreToolUse"].append(copy)
        put(path, data)
        fails = self.lines("FAIL")
        self.assertIn("registered 2 times", fails)
        self.assertIn("was not found", fails)

    def test_fresh_install_has_no_fail(self):
        self.install()
        code, report, _ = self.run_doctor()
        self.assertEqual((code, [i for i in report if i["level"] != "PASS"]), (0, []))

    def test_double_hooks_disabled_hooks_and_drift(self):
        self.install()
        self.settings({"enabledPlugins": {"workbench@claude-code-workbench": True}, "disableAllHooks": True,
                       "autoCompactWindow": 200000, "modelSettings": {"m1": {"autoCompactWindow": 900000}}})
        put(self.claude / "hooks" / install.HOOKS[0], "changed")
        self.assertIn("fire twice", self.lines("FAIL"))
        self.assertIn("disableAllHooks", self.lines("FAIL"))
        self.assertIn("differs", self.lines("WARN"))
        self.assertIn("m1", self.lines("WARN"))
        self.assertEqual(self.run_doctor()[0], 1)

    def test_missing_python_and_removed_handler(self):
        self.install()
        data = json.loads((self.claude / "settings.json").read_text(encoding="utf-8"))
        handler = data["hooks"]["PreToolUse"][0]["hooks"][0]
        handler.update(command=str(self.claude / "no-python"), args=[str(self.claude / "hooks" / install.HOOKS[0])])
        self.settings(data)
        self.assertIn("was not found", self.lines("FAIL"))
        self.assertIn("no longer in settings.json", self.lines("FAIL"))

    def test_mode_state(self):
        put(self.claude / "mode", "SECRETMODE\n")
        put(self.claude / "mode-backup.json", "{broken")
        put(self.claude / "mode-backup.history" / "000001.json", "[]")
        put(self.claude / "skills-off" / "lost" / "SKILL.md", "x")
        put(self.claude / "mode-research-cache.json",
            {"version": 1, "entries": {"a": {"savedAt": time.time() - 8 * 86400}, "b": {"savedAt": time.time()}}})
        warnings = self.lines("WARN")
        for text in ("unknown value", "mode-backup.json is broken", "000001.json is broken", "lost",
                     "1 research cache"):
            self.assertIn(text, warnings)
        self.assertNotIn("SECRETMODE", self.run_doctor()[2])

    def test_recorded_agents_under_the_old_manifest_name_are_not_orphans(self):
        put(self.claude / install.OLD_MANIFEST, {})
        put(self.claude / "mode-backup.json", {"skillMoves": [{"name": "architect.md"}]})
        put(self.claude / "agents-off" / "architect.md", "x")
        self.assertNotIn("agents-off/", self.lines("WARN"))

    def test_compaction_overrides_and_parked_agents(self):
        put(self.claude / "settings.json", {"autoCompactWindow": 200000, "autoCompactEnabled": False,
                                            "env": {"DISABLE_AUTO_COMPACT": "TOPSECRET"}})
        put(self.project / ".claude" / "settings.json", {"autoCompactWindow": 900000})
        put(self.claude / "agents-off" / "stray.md", "x")
        warnings = self.lines("WARN")
        for text in ("DISABLE_AUTO_COMPACT", "autoCompactEnabled", "project settings override", "agents-off/",
                     "stray.md"):
            self.assertIn(text, warnings)
        self.assertNotIn("TOPSECRET", self.run_doctor()[2])

    def test_bad_settings_missing_dir_and_bad_input(self):
        put(self.claude / "settings.json", '{"env": "TOPSECRET",')
        code, _, text = self.run_doctor()
        self.assertEqual(code, 1)
        self.assertNotIn("TOPSECRET", text)
        self.claude = self.claude / "absent"
        self.assertIn("does not exist", self.lines("FAIL"))
        with self.assertRaises(SystemExit) as raised, contextlib.redirect_stderr(io.StringIO()):
            doctor.main(["--project", str(self.project / "absent")])
        self.assertEqual(raised.exception.code, 2)

    def test_home_is_shown_as_tilde(self):
        self.assertEqual(doctor.show(Path.home() / "x"), "~/x")

    @unittest.skipUnless(shutil.which("git"), "git not available")
    def test_project_checks(self):
        self.git("init", "-q")
        for name in (".env", ".env.example", "deploy.pem", "app.py"):
            put(self.project / name, "VALUE=TOPSECRET")
        self.git("add", "-f", ".")
        code, _, text = self.run_doctor()
        self.assertEqual(code, 1)
        self.assertIn("2 secret-looking", text)
        self.assertNotIn(".env.example", text)
        self.assertNotIn("TOPSECRET", text)
        self.assertIn("no deny rule", text)
        self.assertIn("does not cover .env", text)
        put(self.project / ".gitignore", ".env\n")
        put(self.project / ".claude" / "settings.json", {"permissions": {"deny": ["Read(**/.env)"]}})
        passed = self.lines("PASS")
        self.assertIn(".gitignore covers .env", passed)
        self.assertIn("deny rule keeps .env", passed)

    def test_run_writes_nothing(self):
        self.install()
        put(self.claude / "mode-backup.json", "{broken")
        if shutil.which("git"):
            self.git("init", "-q")
            put(self.project / "a.txt", "a")
            self.git("add", ".")
        cache = Path(self.temp) / "pycache"
        env = dict(os.environ, PYTHONPYCACHEPREFIX=str(cache))
        env.pop("PYTHONDONTWRITEBYTECODE", None)
        before = snapshot(self.claude), snapshot(self.project)
        run = subprocess.run([sys.executable, str(ROOT / "tools" / "doctor.py"), "--claude-dir", str(self.claude),
                              "--project", str(self.project)], capture_output=True, env=env)
        self.assertIn(run.returncode, (0, 1), run.stderr)
        self.assertEqual((snapshot(self.claude), snapshot(self.project)), before)
        self.assertEqual([p for p in cache.rglob("install*.pyc")], [])


if __name__ == "__main__":
    unittest.main()
