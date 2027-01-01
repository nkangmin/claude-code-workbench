"""/toggle: single skills, plugins and connectors off and on, next to the mode switch and the user's own rules."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TOOL = ROOT / "setup" / "skills" / "toggle" / "toggle.py"
SWITCH = ROOT / "setup" / "skills" / "mode-pick" / "fast_switch.py"
FAKE = """import json,sys,os
p=os.path.join(os.environ["ROOT_DIR"],"settings.json"); s=json.load(open(p,encoding="utf-8"))
if sys.argv[1]!="plugin" or sys.argv[3]=="broken@m": sys.exit(1)
s.setdefault("enabledPlugins",{})[sys.argv[3]]=sys.argv[2]=="enable"; json.dump(s,open(p,"w",encoding="utf-8"))
"""


class Toggle(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name)
        self.root, self.proj = base / "claude", base / "proj"
        self.proj.mkdir()
        for name in ("my-notes", "figma"):
            (self.root / "skills" / name).mkdir(parents=True)
            (self.root / "skills" / name / "SKILL.md").write_text("---\nname: x\ndescription: d %s\n---\nbody" % name, encoding="utf-8")
        pack = base / "pack" / "skills" / "draw"
        pack.mkdir(parents=True)
        (pack / "SKILL.md").write_text("x", encoding="utf-8")
        (self.root / "plugins").mkdir()
        (self.root / "plugins" / "installed_plugins.json").write_text(json.dumps({"plugins": {
            "art@m": [{"installPath": str(base / "pack")}], "broken@m": [], "workbench@w": []}}), encoding="utf-8")
        self.before = {"model": "x", "permissions": {"deny": ["Read(.env)", "mcp__Secret__*"]}}
        self.save(self.before)
        fake = base / "fake.py"
        fake.write_text(FAKE, encoding="utf-8")
        self.env = dict(os.environ, ROOT_DIR=str(self.root), PYTHONDONTWRITEBYTECODE="1",
                        WORKBENCH_CLAUDE_BIN=json.dumps([sys.executable, str(fake)]))

    def save(self, data):
        (self.root / "settings.json").write_text(json.dumps(data), encoding="utf-8")

    def settings(self):
        return json.loads((self.root / "settings.json").read_text(encoding="utf-8"))

    def call(self, *args, code=0, tool=TOOL):
        done = subprocess.run([sys.executable, str(tool), *args, "--claude-dir", str(self.root)], capture_output=True,
                              env=self.env, cwd=self.proj, timeout=60)
        self.assertEqual(done.returncode, code, (done.stdout + done.stderr).decode("utf-8", "replace")[-600:])
        return json.loads(done.stdout.decode("utf-8"))

    def test_off_twice_then_on_gives_the_same_settings(self):
        out = self.call("off", "my-notes", "slack", "docx", "--servers", "Slack,Notion")
        self.assertEqual(out["changed"], ["skill:my-notes", "connector:Slack", "skill:docx"])
        self.assertIn("claude.ai/customize/connectors", out["user_steps"][0])
        now = self.settings()
        self.assertEqual(now["skillOverrides"], {"my-notes": "off", "docx": "off"})
        self.assertEqual(now["permissions"]["deny"], ["Read(.env)", "mcp__Secret__*", "mcp__Slack__*"])
        again = self.call("off", "my-notes", "Slack", "docx", "--servers", "Slack")
        self.assertEqual((again["changed"], len(again["already"]), self.settings()), ([], 3, now))
        self.call("on", "my-notes", "Slack", "docx")
        self.assertEqual(self.settings(), self.before)

    def test_undo(self):
        self.call("off", "connector:Notion", "--servers", "Notion")
        self.call("undo")
        self.assertEqual(self.settings(), self.before)
        self.call("undo")  # undo of the undo
        self.assertIn("mcp__Notion__*", self.settings()["permissions"]["deny"])

    def test_wrong_names_change_nothing(self):
        out = self.call("off", "my-notes", "figma", "--servers", "Figma", code=2)
        self.assertEqual(out["choices"], ["skill:figma", "connector:Figma"])
        self.assertEqual(self.call("off", "notes", code=2)["choices"], ["skill:my-notes"])
        for bad in (["off"], ["off", "toggle", "--builtin", "toggle"], ["off", "plugin:workbench"],
                    ["off", "ccd_connectors", "--servers", "ccd_connectors"], ["undo"], ["off", "no such thing"]):
            self.call(*bad, code=2)
        self.assertEqual(self.settings(), self.before)

    def test_a_rule_the_user_wrote_stays(self):
        out = self.call("on", "connector:Secret", code=1)
        self.assertEqual(out["refused"][0]["rule"], "mcp__Secret__*")
        self.assertEqual(self.settings(), self.before)

    def test_plugins_and_plugin_skills(self):
        self.assertEqual(self.call("off", "art")["changed"], ["plugin:art@m"])
        self.assertIs(self.settings()["enabledPlugins"]["art@m"], False)
        self.call("on", "art")
        self.assertIs(self.settings()["enabledPlugins"]["art@m"], True)
        self.assertEqual(self.call("off", "broken", code=1)["failed"][0]["name"], "plugin:broken@m")
        self.call("off", "skill:art:draw")
        self.assertIn("Skill(art:draw)", self.settings()["permissions"]["deny"])
        self.call("on", "art:draw")
        self.assertNotIn("Skill(art:draw)", self.settings()["permissions"]["deny"])

    def test_works_next_to_the_mode_switch(self):
        sys.path.insert(0, str(SWITCH.parent))
        import fast_switch
        fast_switch.settings_switch(self.root, ["docx", "pdf"], ["Gmail", "Canva"])
        self.call("off", "pdf", "connector:Canva")  # already hidden by the mode: now it is the user's choice
        self.call("on", "docx", "connector:Gmail")
        self.call("restore", tool=SWITCH)
        now = self.settings()
        self.assertEqual(now["skillOverrides"], {"pdf": "off"})
        self.assertEqual(now["permissions"]["deny"], ["Read(.env)", "mcp__Secret__*", "mcp__Canva__*"])

    def test_list_and_unused(self):
        self.assertIsNone(self.call("list")["unused"])  # no transcripts: no claim
        logs = self.root / "projects" / "p"
        logs.mkdir(parents=True)
        (logs / "a.jsonl").write_text('{"type":"tool_use","name":"mcp__Slack__send"}\n'.replace('"type":"tool_use"', '"type": "tool_use"')
                                      + '{"type": "tool_use", "name": "Skill", "input": {"skill": "figma"}}\n', encoding="utf-8")
        self.call("off", "docx")
        out = self.call("list", "--servers", "Slack,Notion,ccd_connectors", "--builtin", "pdf")
        self.assertEqual(out["unused"]["skills"], ["my-notes", "pdf"])
        self.assertEqual(out["unused"]["connectors"], ["Notion"])
        self.assertEqual(out["off"]["skills"], {"docx": "toggle"})
        self.assertEqual(out["off"]["connectors"], {"Secret": "user"})

    def test_broken_settings_are_left_alone(self):
        (self.root / "settings.json").write_text("{oops", encoding="utf-8")
        self.call("off", "docx", code=2)
        self.assertEqual((self.root / "settings.json").read_text(encoding="utf-8"), "{oops")


if __name__ == "__main__":
    unittest.main()
