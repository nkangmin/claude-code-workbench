"""Phase 4: router sizer, ownership trigger C, nudge packet, agent right-sizing."""
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "setup" / "hooks"))
import workbench_nudge as nudge  # noqa: E402
import workbench_orchestrate_guard as guard  # noqa: E402
import workbench_router as router  # noqa: E402

PLAN = """# PLAN

## Owned files
- setup/hooks/: a.py (new), b.py
- `install.py` - registers it

## Risks
- tests/other.py is mentioned here only
"""


class Sizer(unittest.TestCase):
    def test_multi_file_change_gets_a_dispatch_spec(self):
        note = router.size_note("fix the bug in a.py and b.py and add a test in c_test.py")
        self.assertIn("L2", note)
        self.assertIn("implementer", note)
        self.assertLessEqual(len(note.encode()), 200)

    def test_list_items(self):
        self.assertIn("L2 (3 parts)", router.size_note("add these:\n1. a\n2. b\n3. c"))

    def test_single_file_and_questions_stay_silent(self):
        for prompt in ("fix the bug in a.py", "what does a.py and b.py do?", "hello", "이 함수 이름 바꿔줘"):
            self.assertEqual(router.size_note(prompt), "", prompt)
            self.assertEqual(router.route(prompt, "", ""), "", prompt)

    def test_l3_wins_over_size(self):
        self.assertEqual(router.route("implement payment in a.py and b.py", "", ""), router.L3_NOTE)


class Teams(unittest.TestCase):
    def test_every_mode_team_respects_parked_agents_and_200_bytes(self):
        from workbench_modes import AGENTS, MODES
        prompt = "fix " + " ".join("f%d.py" % i for i in range(40))
        for mode in MODES:
            note = router.size_note(prompt, mode)
            self.assertIn("L2 (40 parts)", note, mode)
            self.assertLessEqual(len(note.encode()), 200, mode)
            for agent in AGENTS.get(mode, {}).get("off", ()):
                self.assertNotIn(agent, note, mode)

    def test_pure_question_gets_no_mode_note(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": tmp}):
            Path(tmp, "mode").write_text("coding\n", encoding="utf-8")
            self.assertEqual(router.route("what is a market analysis?", tmp, "k"), "")
            self.assertIn("Mode note", router.route("do a market analysis", tmp, "k"))

    def test_nudge_falls_back_where_the_debugger_is_parked(self):
        signs = ["a", "b", "a"]
        for helpers, want in ((nudge.HELPER, "fresh debugger subagent"),
                              (nudge.FALLBACK, "fresh general-purpose subagent (sonnet)")):
            text = nudge.directive(signs[:2] + signs[:1], helpers)[0] or nudge.directive(["x"] * 3, helpers)[0]
            self.assertIn(want, text)
            self.assertIn("Bash calls in a row have failed", text)
            self.assertEqual(text.count("opus reviewer"), 1)
        self.assertIn("the same command failed twice", nudge.SAME % nudge.FALLBACK[1])


class Ownership(unittest.TestCase):
    def check(self, plan, path):
        with tempfile.TemporaryDirectory() as tmp, tempfile.TemporaryDirectory() as cfg:
            Path(cfg, "mode").write_text("coding\n", encoding="utf-8")
            if plan is not None:
                Path(tmp, "PLAN.md").write_text(plan, encoding="utf-8")
            with mock.patch.dict(os.environ, {"CLAUDE_PROJECT_DIR": tmp, "CLAUDE_CONFIG_DIR": cfg}):
                return guard.check({"session_id": "s1", "cwd": tmp, "tool_input": {"file_path": os.path.join(tmp, path)}})

    def test_parses_owned_list(self):
        self.assertEqual(guard.plan_owned.__name__, "plan_owned")
        self.assertEqual(guard.owned_items("setup/hooks/: a.py (new), b.py"), ["setup/hooks/a.py", "setup/hooks/b.py"])

    def test_edit_outside_the_list_is_denied(self):
        self.assertIn("ownership", self.check(PLAN, "src/other.py"))
        self.assertIn("ownership", self.check(PLAN, "lib/other.py"))

    def test_edit_inside_the_list_is_allowed(self):
        self.assertIsNone(self.check(PLAN, "setup/hooks/a.py"))
        self.assertIsNone(self.check(PLAN, "install.py"))

    def test_no_plan_or_no_list_never_triggers_c(self):
        self.assertIsNone(self.check(None, "src/x.py"))
        self.assertIsNone(self.check("# PLAN\n- do things\n", "src/x.py"))

    def test_docs_and_tests_are_exempt(self):
        self.assertIsNone(self.check(PLAN, "notes.md"))
        self.assertIsNone(self.check(PLAN, "tests/test_x.py"))


class Packet(unittest.TestCase):
    def test_packet_is_short_masks_secrets_and_never_quotes_the_error(self):
        text = nudge.packet("curl -H token=abc123 x", "Traceback\n  File a.py:12\nValueError: bad key=SECRET99")
        self.assertIn("a.py:12", text)
        self.assertNotIn("abc123", text)
        self.assertNotIn("SECRET99", text)  # the error text is never quoted
        self.assertNotIn("ValueError", text)
        self.assertLessEqual(len(text), 200)

    def test_empty_when_nothing_known(self):
        self.assertEqual(nudge.packet("", ""), "")


class Agents(unittest.TestCase):
    def test_web_reader_is_haiku(self):
        text = (ROOT / "setup" / "agents" / "web-reader.md").read_text(encoding="utf-8")
        self.assertIn("model: haiku", text)


if __name__ == "__main__":
    unittest.main()
