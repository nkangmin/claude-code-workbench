"""The two-command mode switch, against a pretend `claude` command: fewer than 10 tips, and everything comes back."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SKILL = ROOT / "setup" / "skills" / "mode-pick"
sys.path.insert(0, str(ROOT / "tests"))
from test_modes import FAKE_CLAUDE  # noqa: E402


class Switch(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name)
        self.root, fake, self.proj = base / "claude", base / "fake", base / "proj"
        for folder in (self.root, fake, self.proj):
            folder.mkdir()
        (base / "home" / "Documents").mkdir(parents=True)
        self.home = base / "home"
        (fake / "claude.py").write_text(FAKE_CLAUDE, encoding="utf-8")
        (fake / "plugins.json").write_text(json.dumps([
            {"id": n, "scope": "user", "enabled": True, "description": d}
            for n, d in (("ponytail@x", "min code"), ("context-mode@context-mode", "data sandbox"), ("workbench@w", "kit"))]))
        self.env = dict(os.environ, FAKE_HOME=str(fake), WORKBENCH_APP_DATA=str(fake / "app"), HOME=str(base / "home"), USERPROFILE=str(base / "home"), PYTHONDONTWRITEBYTECODE="1",
                        WORKBENCH_CLAUDE_BIN=json.dumps([sys.executable, str(fake / "claude.py")]))
        self.env.pop("WORKBENCH_STATE_DIR", None)
        market = self.root / "plugins" / "marketplaces" / "claude-plugins-official" / ".claude-plugin"
        market.mkdir(parents=True)
        names = json.loads((SKILL / "trusted_registry.json").read_text(encoding="utf-8"))["info"]["plugins"]
        (market / "marketplace.json").write_text(json.dumps({"plugins": [
            {"name": n, "source": "./plugins/" + n, "description": n + " data analysis"} for n in names]}))
        (self.root / "plugins" / "known_marketplaces.json").write_text(json.dumps({"claude-plugins-official": {
            "source": {"source": "github", "repo": "anthropics/claude-plugins-official"}}}))
        self.before = {"skillOverrides": {"docx": "on"}, "permissions": {"deny": ["Read(.env)"]}, "model": "x"}
        (self.root / "settings.json").write_text(json.dumps(self.before))

    def run_switch(self, *args):
        out = subprocess.run([sys.executable, str(SKILL / "fast_switch.py"), *args, "--claude-dir", str(self.root)],
                             capture_output=True, env=self.env, cwd=self.proj, timeout=60)
        self.assertEqual(out.returncode, 0, (out.stderr + out.stdout).decode()[-800:])
        return json.loads(out.stdout)

    def settings(self):
        return json.loads((self.root / "settings.json").read_text())

    def test_a_dry_run_apply_changes_nothing(self):
        offer = self.run_switch("offer", "coding", "build", "--lang", "ko")
        pick = offer["ask"]["questions"][0]["options"][0]["label"]

        def snapshot():
            return {str(p): p.read_bytes() for base in (self.root, self.home, self.proj.parent / "fake")
                    for p in base.rglob("*") if p.is_file() and "app" not in p.parts and p.name not in ("calls.log", "lang.json")}

        before = snapshot()
        done = self.run_switch("apply", "--pick", pick, "--dry-run")
        self.assertTrue(done["dry_run"])
        after = snapshot()
        self.assertEqual(sorted(k for k in set(before) | set(after) if before.get(k) != after.get(k)), [])
        self.assertTrue(self.run_switch("apply")["ok"])  # the offer is still there

    def test_offer_apply_restore(self):
        offer = self.run_switch("offer", "data", "stats", "--lang", "ko", "--servers", "Notion,Figma,ccd_connectors,Weird")
        self.assertEqual(self.settings(), self.before)  # an offer changes nothing
        picks = [o["label"] for q in offer["ask"]["questions"][:-1] for o in q["options"]]
        self.assertTrue(1 <= len(picks) < 10, picks)
        self.assertLess(len(json.dumps(offer, ensure_ascii=False).encode()), 6000)
        where = offer["ask"]["questions"][-1]
        self.assertEqual([o["label"] for o in where["options"]], ["문서 폴더", "나중에"])
        self.assertLessEqual(len(offer["ask"]["questions"]), 4)  # what one AskUserQuestion call takes
        done = self.run_switch("apply", "--brain", "문서 폴더")
        folder = self.home / "Documents" / "워크벤치 두뇌"
        self.assertEqual(Path(done["brain"]).resolve(), folder.resolve())
        self.assertTrue((folder / "데이터" / "스타일.md").is_file())
        self.assertIn("Second brain (data)", done["rules_now"])
        now = self.settings()
        self.assertIn("mcp__Figma__*", now["permissions"]["deny"])
        self.assertNotIn("mcp__ccd_connectors__*", now["permissions"]["deny"])  # part of the app
        self.assertNotIn("mcp__Weird__*", now["permissions"]["deny"])  # unknown: left alone
        self.assertIn("Read(.env)", now["permissions"]["deny"])
        self.assertEqual(now["skillOverrides"]["docx"], "on")  # the user's own choice wins
        self.assertIn("off", now["skillOverrides"].values())
        self.run_switch("restore")
        self.assertEqual(self.settings(), self.before)

    def test_the_folder_is_asked_once_and_later_rests(self):
        self.run_switch("offer", "data", "stats", "--lang", "ko")
        self.assertIsNone(self.run_switch("apply", "--brain", "나중에")["brain"])
        again = self.run_switch("offer", "data", "stats", "--lang", "ko")
        self.assertNotIn("두뇌 위치", [q["header"] for q in (again["ask"] or {"questions": []})["questions"]])

    def test_the_default_folder_is_not_forced_on_the_claude_command(self):
        """CLAUDE_CONFIG_DIR=~/.claude would save MCP servers in ~/.claude/.claude.json, which the app never reads."""
        code = ("import os, sys; sys.path.insert(0, %r); import fast_switch; fast_switch.main(['restore']); "
                "print(repr(os.environ.get('CLAUDE_CONFIG_DIR')))" % str(SKILL))
        env = dict(self.env)
        env.pop("CLAUDE_CONFIG_DIR", None)
        (self.home / ".claude").mkdir()
        done = subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, text=True, timeout=120)
        self.assertEqual(done.stdout.strip().splitlines()[-1], "None", done.stdout + done.stderr)

    def test_every_listed_mode_is_known(self):
        table = json.loads((SKILL / "switches.json").read_text(encoding="utf-8"))
        for modes in table["connectors"].values():
            self.assertLessEqual(set(modes), {"coding", "document", "research", "data", "design"})


if __name__ == "__main__":
    unittest.main()
