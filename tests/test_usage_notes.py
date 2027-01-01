"""Token use by mode, agent and day, the limit that warns once per level, and session notes that are never lost."""
import datetime
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

HOOKS = Path(__file__).resolve().parent.parent / "setup" / "hooks"
sys.path.insert(0, str(HOOKS))
import workbench_state  # noqa: E402
import workbench_usage as usage  # noqa: E402


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name).resolve()
        self.config, self.state, self.proj = base / "config", base / "state", base / "proj"
        self.logs = self.config / "projects" / "p"
        for folder in (self.logs, self.state, self.proj):
            folder.mkdir(parents=True)
        self.main = self.logs / "s1.jsonl"
        self.env = dict(os.environ, CLAUDE_CONFIG_DIR=str(self.config), WORKBENCH_STATE_DIR=str(self.state),
                        CLAUDE_PROJECT_DIR=str(self.proj), PYTHONDONTWRITEBYTECODE="1")
        self.env.pop("WORKBENCH_DISABLED_HOOKS", None)
        (self.config / "mode").write_text("data\n")

    def line(self, ident, tokens, at=None, reread=0, output=0, **more):
        when = datetime.datetime.fromtimestamp(at or time.time(), datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")
        return json.dumps(dict({"type": "assistant", "timestamp": when, "message": {"id": ident, "model": "m", "content": [], "usage": {
            "input_tokens": tokens, "output_tokens": output, "cache_creation_input_tokens": 0, "cache_read_input_tokens": reread}}}, **more)) + "\n"

    def log(self, path, *lines):
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "a", encoding="utf-8") as f:
            f.write("".join(lines))

    def run_py(self, name, *args, **kw):
        return subprocess.run([sys.executable, str(HOOKS / name), *args], capture_output=True, env=self.env, cwd=self.proj, timeout=30, **kw)

    def say(self, prompt="계속해줘", sid="s1", log=None):
        data = {"session_id": sid, "cwd": str(self.proj), "prompt": prompt, "hook_event_name": "UserPromptSubmit",
                "transcript_path": str(log or self.main)}
        return self.run_py("workbench_usage.py", input=json.dumps(data).encode()).stdout.decode()


class Report(Base):
    def data(self):
        return json.loads(self.run_py("workbench_usage.py", "report", "--json").stdout)

    def test_by_mode_agent_and_day(self):
        now = time.time()
        (self.state / "mode-log.jsonl").write_text('{"at": %f, "mode": "data"}\n{"at": %f, "mode": "design"}\nbroken\n' % (now - 200, now - 50))
        self.log(self.main, self.line("a", 100, now - 300), self.line("b", 10, now - 100, reread=900, output=5),
                 self.line("b", 10, now - 100, reread=900, output=40),  # the same reply, logged twice
                 self.line("c", 7, now - 10), '{"half": ')
        self.log(self.logs / "s1" / "subagents" / "agent-x1.jsonl", self.line("d", 1000, now - 90, isSidechain=True))
        (self.logs / "s1" / "subagents" / "agent-x1.meta.json").write_text('{"agentType": "workbench:scout"}')
        self.log(self.logs / "s2.jsonl", self.line("b", 10, now - 100, reread=900, output=40))  # a resumed copy
        found = self.data()
        self.assertEqual({k: usage.new(v) for k, v in found["mode"].items()}, {"?": 100, "data": 1050, "design": 7})
        self.assertEqual({k: usage.new(v) for k, v in found["agent"].items()}, {"main": 157, "workbench:scout": 1000})
        self.assertEqual(sum(usage.new(v) for v in found["day"].values()), 1157)
        text = self.run_py("workbench_usage.py", "report", "--lang", "ko").stdout.decode("utf-8")
        for part in ("1,157", "본 대화", "workbench:scout", "기록 없음"):
            self.assertIn(part, text)

    def test_agent_type_from_the_main_log_when_there_is_no_meta_file(self):
        use = {"type": "assistant", "message": {"content": [{"type": "tool_use", "id": "t1", "name": "Agent", "input": {"subagent_type": "reviewer"}}]}}
        done = {"type": "user", "toolUseResult": {"agentId": "zz"}, "message": {"content": [{"type": "tool_result", "tool_use_id": "t1"}]}}
        self.log(self.main, json.dumps(use) + "\n", json.dumps(done) + "\n")
        self.log(self.logs / "s1" / "subagents" / "agent-zz.jsonl", self.line("q", 5))
        self.assertEqual(list(self.data()["agent"]), ["reviewer"])

    def test_empty_and_old_logs(self):
        self.assertIn("No logs", self.run_py("workbench_usage.py", "report", "--lang", "en").stdout.decode())
        self.log(self.main, self.line("a", 100, time.time() - 40 * 86400))
        self.assertEqual(self.data()["messages"], 0)


class Limit(Base):
    def limit(self, *args):
        out = self.run_py("workbench_usage.py", "budget", *args)
        self.assertEqual(out.returncode, 0, out.stderr)

    def test_amounts(self):
        for text, want in (("500k", 500000), ("50만", 500000), ("1.5m", 1500000), ("2천만 토큰", 20000000), ("1,000", 1000),
                           ("many", None), ("-5", None), ("0", None)):
            self.assertEqual(usage.amount(text), want, text)
        self.assertNotEqual(self.run_py("workbench_usage.py", "budget", "many").returncode, 0)

    def test_silent_without_a_limit_and_the_mode_change_is_noted_once(self):
        self.log(self.main, self.line("a", 10 ** 7))
        self.assertEqual(self.say() + self.say(), "")
        (self.config / "mode").write_text("design\n")
        self.say()
        self.assertEqual([m for _, m in map(lambda l: (0, json.loads(l)["mode"]), (self.state / "mode-log.jsonl").read_text().splitlines())],
                         ["data", "design"])

    def test_warns_once_at_80_and_once_at_100(self):
        self.limit("1000")
        self.log(self.main, self.line("a", 700, reread=10 ** 6))
        self.assertEqual(self.say(), "")  # re-reads do not count
        self.log(self.main, self.line("b", 50), self.line("b", 150))  # one reply that grew: 150, not 200
        first = json.loads(self.say())
        self.assertIn("85%", first["systemMessage"])
        self.assertEqual(self.say(), "")
        self.log(self.logs / "s1" / "subagents" / "agent-x.jsonl", self.line("c", 200))  # subagents count too
        self.assertIn("105%", self.say())
        self.assertEqual(self.say(), "")
        self.limit("off")
        self.log(self.main, self.line("d", 10 ** 6))
        self.assertEqual(self.say(), "")

    def test_a_day_adds_up_over_conversations_and_a_session_does_not(self):
        self.limit("1000")
        self.log(self.main, self.line("a", 600))
        other = self.logs / "s2.jsonl"
        self.log(other, self.line("b", 600))
        self.assertEqual(self.say(), "")
        self.assertIn("120%", self.say(sid="s2", log=other))
        self.limit("off")
        self.limit("1000", "--per", "session")
        self.assertEqual(self.say() + self.say(sid="s2", log=other), "")

    def test_a_half_written_line_is_counted_when_it_is_complete(self):
        self.limit("100")
        whole = self.line("a", 90)
        self.log(self.main, whole[:40])
        self.assertEqual(self.say(), "")
        self.log(self.main, whole[40:])
        self.assertIn("90%", self.say())

    def test_cleanup_keeps_the_limits_and_drops_old_counters(self):
        for name in ("token-limits.json", "token-limits-told.json", "mode-log.jsonl", "usage-s1.json"):
            (self.state / name).write_text("{}")
            os.utime(self.state / name, (1, 1))
        workbench_state.gc(str(self.state))
        self.assertEqual({p.name for p in self.state.iterdir()} & {"token-limits.json", "token-limits-told.json", "mode-log.jsonl", "usage-s1.json"},
                         {"token-limits.json", "token-limits-told.json", "mode-log.jsonl"})


class Notes(Base):
    def write(self, name="SESSION_NOTES.md", folder=None):
        data = {"session_id": "s1", "cwd": str(self.proj), "hook_event_name": "PreToolUse", "tool_name": "Write",
                "tool_input": {"file_path": str((folder or self.proj) / name), "content": "x"}}
        out = self.run_py("workbench_dispatch.py", "pre-edit", input=json.dumps(data).encode())
        self.assertEqual((out.returncode, out.stdout), (0, b""))

    def kept(self):
        folder = self.proj / ".claude" / "session-notes"
        return sorted(folder.iterdir()) if folder.is_dir() else []

    def test_every_version_is_kept_once(self):
        notes = self.proj / "SESSION_NOTES.md"
        self.write()  # nothing there yet
        self.assertEqual(self.kept(), [])
        for text in ("# first: 장점 30개\n", "# second\n", "# first: 장점 30개\n"):
            notes.write_text(text, encoding="utf-8")
            self.write()
            self.write()
        self.assertEqual(sorted(p.read_text(encoding="utf-8") for p in self.kept()), ["# first: 장점 30개\n", "# second\n"])
        out = self.run_py("workbench_notes.py", "search", "장점")
        self.assertEqual(out.returncode, 0)
        self.assertIn("2 line(s)", out.stdout.decode("utf-8"))  # the current notes and the kept version
        self.assertEqual(self.run_py("workbench_notes.py", "show", "../../SESSION_NOTES.md").returncode, 1)

    def test_other_files_and_folders_are_left_alone(self):
        (self.proj / "README.md").write_text("x")
        (self.proj / "sub").mkdir()
        (self.proj / "sub" / "SESSION_NOTES.md").write_text("x")
        self.write("README.md")
        self.write(folder=self.proj / "sub")
        self.assertEqual(self.kept(), [])

    @unittest.skipIf(os.name == "nt", "links need rights on Windows")
    def test_a_link_out_of_the_project_is_not_followed(self):
        outside = self.proj.parent / "outside"
        outside.mkdir()
        (self.proj / ".claude").symlink_to(outside)
        (self.proj / "SESSION_NOTES.md").write_text("x")
        self.write()
        self.assertEqual(list(outside.iterdir()), [])


class Words(unittest.TestCase):
    def test_plain_words_reach_the_tools(self):
        import workbench_router as router
        for prompt, want in (("토큰 사용량 보여줘", "report"), ("하루 토큰 한도 50만으로 해줘", "budget"), ("지난 작업 기록 보여줘", "workbench_notes.py")):
            self.assertIn(want, router.command_note(prompt), prompt)
        for prompt in ("토큰 만료 확인해줘", "토큰 사용량 줄이는 함수 만들어줘", "이전 기록 삭제하는 버튼 추가해줘"):
            self.assertEqual(router.command_note(prompt), "", prompt)


if __name__ == "__main__":
    unittest.main()
