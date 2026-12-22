"""Context growth, early rot warning, stuck directive and the quantitative report."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HOOKS = ROOT / "setup" / "hooks"
sys.path.insert(0, str(HOOKS))
sys.path.insert(0, str(ROOT / "tools"))
import diagnose  # noqa: E402
import workbench_context as context  # noqa: E402
import workbench_nudge as nudge  # noqa: E402


def reply(n, size, *blocks):
    return {"type": "assistant", "message": {"id": "m%d" % n, "content": list(blocks),
                                             "usage": {"input_tokens": size}}}


def use(i, name="Bash", **tool_input):
    return {"type": "tool_use", "id": str(i), "name": name, "input": tool_input}


def result(i, text="", error=False):
    return {"type": "user", "message": {"content": [
        {"type": "tool_result", "tool_use_id": str(i), "content": text, "is_error": error}]}}


def temp(case):
    folder = Path(tempfile.mkdtemp())
    case.addCleanup(shutil.rmtree, folder)
    return folder


def run(name, payload, folder, **env):
    return subprocess.run([sys.executable, str(HOOKS / name)], input=json.dumps(payload).encode(),
                          capture_output=True, check=True,
                          env={**os.environ, "CLAUDE_CONFIG_DIR": str(folder), "WORKBENCH_STATE_DIR": str(folder), **env}).stdout.decode()


class Stats(unittest.TestCase):
    def test_growth_turns_and_duplicate_reads(self):
        read = {"file_path": "a.py", "offset": 1, "limit": 5}
        items = [reply(1, 1000, use(1, "Read", **read)), result(1, "x" * 10),
                 reply(2, 3000, use(2, "Read", **read)), reply(2, 3000), result(2, "x" * 10),
                 reply(3, 7000, use(3, "Edit", file_path="a.py")), result(3, "ok"),
                 reply(4, 6900, use(4, "Read", **read)), result(4, "x" * 10),
                 dict(reply(5, 90000), isSidechain=True)]
        stats = context.session_stats(items)
        self.assertEqual((stats["turns"], stats["growth"]), (4, [2000, 4000, 0]))
        self.assertEqual(context.growth_rate(stats), 2000)
        self.assertEqual((stats["dup_reads"], stats["dup_chars"]), (1, 10))

    def test_note_names_the_reset_length_and_stays_short(self):
        for i in range(3):
            text = context.note(context.FIRST + i * context.STEP, 0, 2000)[0]
            self.assertIn("about every 24 replies", text)
            self.assertLess(len(text), 450)


class Rot(unittest.TestCase):
    def test_once_until_the_context_shrinks(self):
        folder = temp(self)
        log = folder / "t.jsonl"

        def ask(size, **env):
            rows = [reply(1, size, use(1)), result(1, "e" * 60000, True)]
            log.write_text("".join(json.dumps(r) + "\n" for r in rows))
            payload = {"transcript_path": str(log), "session_id": "rot", "prompt": "계속"}
            return run("workbench_context.py", payload, folder, **env)

        self.assertEqual(ask(30000), "")
        self.assertEqual(ask(50000, WORKBENCH_DISABLED_HOOKS="context"), "")
        first = json.loads(ask(50000))
        self.assertIn("noisy", first["hookSpecificOutput"]["additionalContext"])
        self.assertLess(len(first["hookSpecificOutput"]["additionalContext"]), 450)
        self.assertIn("토큰", first["systemMessage"])
        self.assertEqual(ask(80000), "")
        self.assertEqual(ask(65000), "")  # not a real shrink
        self.assertIn("noisy", ask(45000))

    def test_quiet_session_is_left_alone(self):
        stats = context.session_stats([reply(1, 50000, use(1)), result(1, "x" * 5000)])
        self.assertIsNone(context.rot_note(50000, stats, "go"))


class RotAdvice(unittest.TestCase):
    def note(self, errors, prompt="go"):
        rows = []
        for i, error in enumerate(errors):
            rows += [reply(i, 50000, use(i)), result(i, "e" * 20000, error)]
        return context.rot_note(50000, context.session_stats(rows), prompt)

    def test_repeated_failures_call_for_a_fresh_context_not_compact(self):
        for prompt, language in (("계속", "실패"), ("go", "Failures")):
            text, said = self.note([True] * 3, prompt)
            for part in ("Not /compact", "/handoff then /clear", "debugger subagent", "noisy"):
                self.assertIn(part, text)
            self.assertLess(len(text), 450)
            self.assertIn(language, said)
            self.assertIn("/handoff", said)

    def test_bulk_without_failures_calls_for_compact_or_a_subagent(self):
        for errors in ([False] * 3, [True, True, False]):
            text, said = self.note(errors)
            self.assertIn("/compact, or give bulky output to a subagent", text)
            self.assertNotIn("/clear", text + said)
            self.assertIn("Consider /compact", said)


class Stuck(unittest.TestCase):
    def call(self, errors, current):
        folder = temp(self)
        rows = []
        for i, error in enumerate(errors):
            rows += [reply(i, 1000, use(i, command="run %d" % i)), result(i, error, True)]
        log = folder / "t.jsonl"
        log.write_text("".join(json.dumps(r) + "\n" for r in rows))
        out = run("workbench_nudge.py", {"tool_name": "Bash", "tool_use_id": "now", "transcript_path": str(log),
                                        "error": current, "tool_input": {"command": "new"}}, folder)
        return json.loads(out)["hookSpecificOutput"]["additionalContext"] if out else ""

    def test_speaks_once_per_streak_without_quoting_the_error(self):
        self.assertEqual(self.call(["SECRET-1"], "SECRET-2"), "")
        text = self.call(["SECRET-1", "SECRET-2"], "SECRET-3")
        self.assertIn("fresh debugger subagent", text)
        self.assertNotIn("SECRET", text)
        for n in (3, 5):
            self.assertEqual(self.call(["SECRET"] * n, "SECRET"), "")

    def test_alternating_errors_and_signatures(self):
        self.assertEqual(nudge.signature("Exit code 1\nKeyError at a.py:3"), nudge.signature("KeyError at a.py:9"))
        self.assertNotEqual(nudge.signature("KeyError"), nudge.signature("TypeError"))
        self.assertEqual(nudge.verdict(["a", "b", "a"]), "the errors alternate")


class Quantitative(unittest.TestCase):
    def test_no_data_is_n_a(self):
        data = diagnose.analyze(str(temp(self)))
        q = data["quantitative"]
        self.assertEqual([k for k, v in q.items() if v not in (None, [])], [])
        self.assertIn("n/a", diagnose.text_report(data))

    def test_measured_values_and_recommendations(self):
        folder = temp(self)
        rows = []
        for i in range(60):
            rows += [reply(i, 10000 + 2000 * i, use(i, "Read", file_path="SECRET.py")), result(i, "y" * 9000)]
        (folder / "s.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
        data = diagnose.analyze(str(folder))
        q = data["quantitative"]
        self.assertEqual((q["duplicate_reads"], q["duplicate_read_chars"]), (59, 59 * 9000))
        self.assertEqual((q["mean_session_replies"], q["optimal_reset_replies"]), (60, 24))
        self.assertGreater(q["reread_tax_multiplier"], 1)
        self.assertEqual(q["cache_hit_ratio"], 0)
        self.assertEqual(len(q["recommendations"]), 3)
        self.assertNotIn("SECRET", json.dumps(data["quantitative"]) + diagnose.text_report(data))


class CompactEncoding(unittest.TestCase):
    def test_korean_notes_come_back_as_utf8_whatever_the_code_page(self):
        import os, subprocess, sys, tempfile
        from pathlib import Path
        hook = Path(__file__).resolve().parent.parent / "setup" / "hooks" / "workbench_compact.py"
        with tempfile.TemporaryDirectory() as folder:
            Path(folder, "SESSION_NOTES.md").write_text("푸시\n", encoding="utf-8")
            cfgdir = tempfile.TemporaryDirectory()
            self.addCleanup(cfgdir.cleanup)
            cfg = Path(cfgdir.name)
            (cfg / ".claude.json").write_text(json.dumps({"projects": {Path(folder).resolve().as_posix(): {"hasTrustDialogAccepted": True}}}), encoding="utf-8")
            out = subprocess.run([sys.executable, str(hook)], input=("{\"cwd\": \"%s\"}" % Path(folder).as_posix()).encode("utf-8"),
                                 env=dict(os.environ, PYTHONUTF8="0", PYTHONIOENCODING="cp949", WORKBENCH_DISABLED_HOOKS="", CLAUDE_CONFIG_DIR=str(cfg)),
                                 capture_output=True, check=True).stdout
        self.assertIn("푸시", out.decode("utf-8"))


class ReviewFindings(unittest.TestCase):
    def setUp(self):
        import sys
        from pathlib import Path
        sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "setup" / "hooks"))
        self.addCleanup(sys.path.pop, 0)

    def test_compact_boundary_forgets_the_old_size(self):
        import json
        import workbench_context as context
        lines = [json.dumps({"message": {"usage": {"input_tokens": 190000}}}),
                 json.dumps({"type": "system", "subtype": "compact_boundary"})]
        self.assertEqual(context.context_tokens(lines), 0)

    def test_a_shrinking_reply_pulls_the_growth_rate_down(self):
        import json
        import workbench_context as context
        lines = [json.dumps({"type": "assistant", "message": {"id": str(i), "usage": {"input_tokens": size}}})
                 for i, size in enumerate((100000, 105000, 90000, 95000))]
        stats = context.session_stats([json.loads(line) for line in lines])
        self.assertLess(context.growth_rate(stats), 5000)

    def test_checks_behind_wrappers_count(self):
        import workbench_stop as stop
        for command in ("timeout 60s pytest", "uvx ruff check .", "flutter test", "mix test"):
            self.assertTrue(stop.verifies(command), command)

    def test_a_syntax_report_names_the_python_that_checked(self):
        import workbench_fast_check as fast
        self.assertIn("checked with Python", fast.python_error(b"def (:\n"))


if __name__ == "__main__":
    unittest.main()
