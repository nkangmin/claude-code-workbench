"""Original data files stay as they were; an approval covers only the risk that was asked about."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HOOKS = Path(os.environ.get("TEST_HOOKS_DIR") or Path(__file__).resolve().parent.parent / "setup" / "hooks")


class Base(unittest.TestCase):
    mode = "data"

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name).resolve()
        self.proj, config = base / "proj", base / "config"
        self.proj.mkdir()
        config.mkdir()
        (config / "mode").write_text(self.mode + "\n")
        self.env = dict(os.environ, WORKBENCH_STATE_DIR=str(base / "state"), CLAUDE_CONFIG_DIR=str(config),
                        CLAUDE_PROJECT_DIR=str(self.proj), PYTHONDONTWRITEBYTECODE="1")
        self.env.pop("WORKBENCH_DISABLED_HOOKS", None)
        self.sales = self.proj / "sales.csv"
        self.sales.write_text("a,b\n1,2\n")

    def hook(self, group, **data):
        out = subprocess.run([sys.executable, str(HOOKS / "workbench_dispatch.py"), group], capture_output=True, env=self.env,
                             input=json.dumps(dict(data, session_id="s", cwd=str(self.proj))).encode(), timeout=30).stdout
        return json.loads(out).get("hookSpecificOutput", {}) if out.strip() else {}

    def bash(self, command):
        return self.hook("pre-bash", hook_event_name="PreToolUse", tool_name="Bash", tool_input={"command": command}).get("permissionDecision")

    def write(self, name):
        return self.hook("pre-edit", hook_event_name="PreToolUse", tool_name="Write",
                         tool_input={"file_path": str(self.proj / name), "content": "x"}).get("permissionDecision")

    def say(self, prompt):
        return self.hook("user-prompt", hook_event_name="UserPromptSubmit", prompt=prompt)


class Originals(Base):
    def test_writes_onto_an_original_are_denied(self):
        for command in ("echo x > sales.csv", "sed -i 's/1/2/' sales.csv", "rm sales.csv", "rm *.csv", "mv sales.csv old.csv",
                        "sort sales.csv -o sales.csv", "cp other.csv sales.csv",
                        "python3 -c \"import pandas as pd; df.to_csv('sales.csv')\""):
            self.assertEqual(self.bash(command), "deny", command)
        self.assertEqual(self.write("sales.csv"), "deny")

    def test_reading_and_new_files_are_free(self):
        for command in ("cat sales.csv", "cp sales.csv output/s.csv", "sort sales.csv > output/sorted.csv", "python3 clean.py"):
            self.assertIsNone(self.bash(command), command)
        self.assertIsNone(self.write("output/x.csv"))
        self.assertIsNone(self.write("made.csv"))
        (self.proj / "made.csv").write_text("x")
        self.assertIsNone(self.bash("rm made.csv"))

    def test_a_script_that_breaks_an_original_is_reported_and_undone(self):
        self.bash("python3 clean.py")
        self.sales.write_text("broken")
        after = self.hook("post-bash", hook_event_name="PostToolUse", tool_name="Bash", tool_input={"command": "python3 clean.py"})
        self.assertIn("sales.csv", after["additionalContext"])
        done = subprocess.run([sys.executable, str(HOOKS / "workbench_originals.py"), "restore", "sales.csv"],
                              cwd=self.proj, env=self.env, capture_output=True)
        self.assertEqual(done.returncode, 0, done.stdout)
        self.assertEqual(self.sales.read_text(), "a,b\n1,2\n")

    def test_only_the_users_words_open_it_for_one_turn(self):
        self.assertEqual(self.bash("rm sales.csv"), "deny")
        self.say("원본은 덮어쓰지 마")
        self.assertEqual(self.bash("rm sales.csv"), "deny")
        self.say("원본 파일을 직접 수정해줘")
        self.assertIsNone(self.bash("echo x > sales.csv"))
        self.say("고마워 이제 차트 그려줘")
        self.assertEqual(self.bash("echo x > sales.csv"), "deny")


class CodingMode(Base):
    mode = "coding"

    def test_coding_mode_protects_only_what_is_listed(self):
        self.assertIsNone(self.bash("echo x > sales.csv"))
        (self.proj / ".claude").mkdir()
        (self.proj / ".claude" / "originals.json").write_text('{"protect": ["sales.csv"]}')
        self.assertEqual(self.bash("echo x > sales.csv"), "deny")

    def test_a_yes_covers_only_the_risk_it_was_asked_about(self):
        self.assertEqual(self.write("ui/session.ts"), "deny")
        self.say("응")
        self.assertIsNone(self.write("ui/session.ts"))
        self.assertEqual(self.write("payment/pay.py"), "deny")


if __name__ == "__main__":
    unittest.main()
