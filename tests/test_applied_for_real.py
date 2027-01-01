"""A step that says it is done must be done: the cases an audit of the six modes found."""
import json
import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
SKILLS = ROOT / "setup" / "skills"
sys.path[:0] = [str(ROOT / "tests"), str(SKILLS / "mode-pick"), str(SKILLS / "mode-default"), str(SKILLS / "toggle")]
import mode_backup  # noqa: E402
import toggle  # noqa: E402
from test_fast_switch import Switch  # noqa: E402


class AppliedForReal(Switch):

    def mb(self, *args):
        out = subprocess.run([sys.executable, str(SKILLS / "mode-default" / "mode_backup.py"), *args, "--claude-dir", str(self.root)],
                             capture_output=True, env=self.env, cwd=self.proj, timeout=120)
        return json.loads(out.stdout), out.returncode

    def state(self, name, text):
        folder = self.root / "workbench-state"
        folder.mkdir(exist_ok=True)
        (folder / name).write_text(text, encoding="utf-8")

    def test_a_record_of_the_wrong_file_never_owns_the_users_server(self):
        real = self.home / ".claude"
        real.mkdir()
        (real / ".claude.json").write_text(json.dumps({"mcpServers": {"context7": {"command": "x"}}}))
        (real / "workbench-state").mkdir()
        (real / "workbench-state" / "managed.json").write_text(json.dumps({"mcp": {"context7": {"modes": ["coding"]}}}))
        with mock.patch.object(Path, "home", return_value=self.home), mock.patch.dict("os.environ", {}, clear=True):
            self.assertEqual(mode_backup.load_managed(mode_backup.Store(str(real), True))["mcp"], {})

    def test_verify_does_not_pass_over_an_unreadable_record(self):
        self.state("managed.json", "{trunc")
        block, code = self.mb("verify")
        self.assertEqual((block["ok"], code), (False, 1))

    def test_toggle_says_when_a_skill_is_parked_and_keeps_a_users_own_value(self):
        (self.root / "skills-off" / "docx").mkdir(parents=True)
        record, mode = toggle.state(self.root), {}
        refused = toggle.change("on", [("skill", "docx")], self.root, {}, record, mode)[2]
        self.assertTrue(refused)
        settings = {"skillOverrides": {"pdf": "name-only"}}
        toggle.change("off", [("skill", "pdf")], self.root, settings, record, mode)
        toggle.change("on", [("skill", "pdf")], self.root, settings, record, mode)
        self.assertEqual(settings["skillOverrides"], {"pdf": "name-only"})

    def test_default_shows_what_a_switch_hid(self):
        self.run_switch("offer", "data", "stats", "--lang", "en", "--servers", "Figma")
        done = self.run_switch("apply", "--keep", "no-such-thing")
        self.assertEqual(done["keep_not_found"], ["no-such-thing"])
        self.assertIn("off", self.settings()["skillOverrides"].values())
        self.mb("reset-to-default")
        self.assertEqual(self.settings()["skillOverrides"], self.before["skillOverrides"])
        self.assertEqual(self.settings()["permissions"], self.before["permissions"])

    def test_a_recipe_names_real_paths(self):
        out = subprocess.run([sys.executable, str(ROOT / "setup" / "library" / "recipe.py"), "show", "design:audit"],
                             capture_output=True, env=self.env, timeout=60)
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertNotIn(b"<library>", out.stdout)


for name in [n for n in vars(Switch) if n.startswith("test_")]:  # those run in test_fast_switch
    setattr(AppliedForReal, name, None)
del Switch, name

if __name__ == "__main__":
    unittest.main()
