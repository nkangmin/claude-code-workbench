"""The hooks' per-mode agent table matches the mode skill's, and the rules name it only when something is parked."""
import importlib.util
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.dont_write_bytecode = True
sys.path.insert(0, str(ROOT / "setup" / "hooks"))
import workbench_modes  # noqa: E402
import workbench_session as session  # noqa: E402

spec = importlib.util.spec_from_file_location(
    "_ssot_mode_backup", str(ROOT / "templates" / "basic" / ".claude" / "skills" / "mode-default" / "mode_backup.py"))
mode_backup = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mode_backup)


class Agents(unittest.TestCase):
    def test_same_as_the_mode_skill(self):
        self.assertEqual(workbench_modes.AGENTS, mode_backup.AGENT_POLICY)
        self.assertEqual(set(workbench_modes.AGENTS), set(workbench_modes.WORK_MODES))

    def test_line_only_when_the_mode_parks_something(self):
        for table in (session.EN, session.KO):
            self.assertEqual(session.agent_line("coding", table), "")
            self.assertEqual(session.mode_rules(session.DEFAULT, table), "")
            for mode, policy in workbench_modes.AGENTS.items():
                if not policy["off"]:
                    continue
                with self.subTest(mode=mode, ko=table is session.KO):
                    line = session.agent_line(mode, table)
                    self.assertNotIn("\n", line)
                    self.assertIn(", ".join(policy["off"]), line)
                    self.assertIn(", ".join(policy["on"]), line)
                    self.assertEqual(session.mode_rules(mode, table).split("\n")[-1], line)
        self.assertEqual(session.mode_rules("coding").count("parked"), 0)


if __name__ == "__main__":
    unittest.main()
