"""Offline end to end: each work mode through the hooks a session runs (start, read, bash, edit, stop) and its
own checker. Every step is the real script in a new process with a temporary config folder."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HOOKS = ROOT / "setup" / "hooks"
SKILLS = ROOT / "templates" / "basic" / ".claude" / "skills"

BAD_SVG = '<svg xmlns="http://www.w3.org/2000/svg"><rect></svg>'
GOOD_SVG = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 10 10" role="img"><title>dot</title>'
            '<circle cx="5" cy="5" r="4"/></svg>')
# mode -> (checker script, file it edits, content that passes, content that fails)
CHECKS = {
    "document": ("document/doc_lint.py", "notes.md", "# Title\n\nPlain text.\n", "# Title\n\n[x](missing.md)\n"),
    "research": ("research/research_ledger.py", "report.md",
                 "# Report\n\n- Sales rose 5% in 2026 (https://example.com/a, 2026-12-01).\n",
                 "# Report\n\n- Sales rose 5% in 2026.\n"),
    "data": ("data/data_profile.py", "rows.csv", "a,b\n1,2\n", None),
    "design": ("design/design_lint.py", "icon.svg", GOOD_SVG, BAD_SVG),
}


class Loop(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.tmp = Path(temp.name)
        self.config = self.tmp / "config"
        self.work = self.tmp / "work"
        self.config.mkdir()
        self.work.mkdir()
        self.env = dict(os.environ, CLAUDE_CONFIG_DIR=str(self.config), CLAUDE_PROJECT_DIR=str(self.work),
                        PYTHONUTF8="1", PYTHONDONTWRITEBYTECODE="1", WORKBENCH_DISABLED_HOOKS="", WORKBENCH_COACH="0")
        self.session = 0

    def run_py(self, script, *args, payload=None):
        data = b"" if payload is None else json.dumps(payload).encode("utf-8")
        return subprocess.run([sys.executable, str(script), *args], input=data, capture_output=True, env=self.env,
                              cwd=str(self.work), timeout=60)

    def hook(self, script, payload):
        done = self.run_py(HOOKS / script, payload=payload)
        self.assertEqual(done.returncode, 0, done.stderr)
        out = done.stdout.decode("utf-8")
        return json.loads(out) if out.startswith("{") else out

    def set_mode(self, mode):
        (self.config / "mode").write_text(mode + "\n", encoding="utf-8")

    def denied(self, script, tool, tool_input):
        self.session += 1  # a new session each time: no repeat or ownership state carries over
        out = self.hook(script, {"session_id": "s%d" % self.session, "tool_name": tool, "tool_input": tool_input,
                                 "cwd": str(self.work)})
        return out["hookSpecificOutput"]["permissionDecision"] if out else None

    def stop(self, edited, command=None):
        blocks = [{"type": "tool_use", "name": "Write", "input": {"file_path": str(edited)}}]
        if command:
            blocks.append({"type": "tool_use", "name": "Bash", "input": {"command": command}})
        rows = [{"type": "user", "message": {"content": "change it"}},
                {"type": "assistant", "message": {"content": blocks}}]
        transcript = self.tmp / "t.jsonl"
        transcript.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
        return self.hook("workbench_stop.py", {"transcript_path": str(transcript)})

    def file(self, name, size):
        path = self.work / name
        path.write_text("".join("line %d of some ordinary words %d\n" % (i, i * 7919) for i in range(size // 30))
                        [:size], encoding="utf-8")
        return path

    def guard_still_asks(self):
        self.assertIn(self.denied("workbench_guard.py", "Bash", {"command": "git reset --hard HEAD~3"}),
                      ("ask", "deny"))

    def test_default_is_silent_but_guarded(self):
        self.set_mode("default")
        self.assertEqual(self.hook("workbench_session.py", {}), "")
        self.assertEqual(self.stop(self.work / "a.py"), "")
        self.guard_still_asks()

    def test_each_work_mode(self):
        for mode, (script, name, good, bad) in CHECKS.items():
            with self.subTest(mode):
                self.set_mode(mode)
                self.assertIn("Mode: %s." % mode, self.hook("workbench_session.py", {}))
                target = self.work / name
                target.write_text(good, encoding="utf-8")
                blocked = self.stop(target)
                self.assertEqual(blocked["decision"], "block")
                self.assertIn(script.split("/")[1], blocked["reason"])
                passed = self.run_py(SKILLS / script, str(target))
                self.assertEqual(passed.returncode, 0, passed.stdout + passed.stderr)
                self.assertEqual(self.stop(target, "python %s %s" % (script.split("/")[1], name)), "")
                if bad:
                    target.write_text(bad, encoding="utf-8")
                    self.assertNotEqual(self.run_py(SKILLS / script, str(target)).returncode, 0)
                self.guard_still_asks()

    def test_research_reads_stop_at_12kb(self):
        self.set_mode("research")
        for name, size, want in (("small.txt", 11_000, None), ("large.txt", 14_000, "deny")):
            self.assertEqual(self.denied("workbench_read_guard.py", "Read", {"file_path": str(self.file(name, size))}),
                             want, name)

    def test_data_reads_stop_at_8kb(self):
        self.set_mode("data")
        for name, size, want in (("small.csv", 7_000, None), ("large.csv", 9_000, "deny")):
            self.assertEqual(self.denied("workbench_read_guard.py", "Read", {"file_path": str(self.file(name, size))}),
                             want, name)

    def test_design_checks_css_and_tokens(self):
        lint = SKILLS / "design" / "design_lint.py"
        for name, text, ok in (("a.css", "a { color: #111111; }\n", True), ("b.css", "a { color: #111111;\n", False),
                               ("t.json", '{"color": {"ink": {"value": "#111111"}}}', True),
                               ("u.json", '{"color": ', False)):
            path = self.work / name
            path.write_text(text, encoding="utf-8")
            done = self.run_py(lint, str(path))
            self.assertEqual(done.returncode == 0, ok, (name, done.stdout))


if __name__ == "__main__":
    unittest.main()
