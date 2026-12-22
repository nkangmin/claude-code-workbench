"""Fast syntax check, duplicate and repetitive read guard, and the verifying-command stop gate."""
import json
import os
import random
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

HOOKS = Path(__file__).resolve().parent.parent / "setup" / "hooks"
sys.dont_write_bytecode = True
sys.path.insert(0, str(HOOKS))
import workbench_fast_check as fast  # noqa: E402
import workbench_read_guard as guard  # noqa: E402
import workbench_stop as stop  # noqa: E402


class Temp(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.dir = Path(folder.name)
        self.env = dict(os.environ, CLAUDE_CONFIG_DIR=str(self.dir / "config"),
                        WORKBENCH_STATE_DIR=str(self.dir / "state"), WORKBENCH_DISABLED_HOOKS="")

    def write(self, name, content):
        path = self.dir / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content if isinstance(content, bytes) else content.encode("utf-8"))
        return str(path)

    def hook(self, name, payload, **env):
        raw = payload if isinstance(payload, bytes) else json.dumps(payload).encode()
        done = subprocess.run([sys.executable, str(HOOKS / name)], input=raw, env=dict(self.env, **env),
                              capture_output=True, check=True)
        self.assertEqual(done.stderr, b"")
        return json.loads(done.stdout)["hookSpecificOutput"] if done.stdout else None


class FastCheck(Temp):
    def message(self, path, **env):
        out = self.hook("workbench_fast_check.py", {"tool_input": {"file_path": path}}, **env)
        return out and out["additionalContext"]

    def test_errors_give_name_and_place_but_no_source(self):
        for name, text, place in (("a.py", "x = 1\ndef secretname(:\n", "line 2"),
                                  ("b.py", "x = 1\nsecretname = 'open\n", "line 2"),
                                  ("c.json", '\ufeff{"secretname": 1,}', "line 1, column"),
                                  ("d.md", "# t\n\n````\n```\nsecretname\n```\n", "line 3")):
            message = self.message(self.write(name, text))
            self.assertIn(name, message or "", name)
            self.assertIn(place, message, name)
            self.assertNotIn("secretname", message, name)
            self.assertLessEqual(len(message.split("\n")), 2)

    def test_good_and_skipped_files_are_silent(self):
        for name, text in (("a.py", "\ufeffx = '\\d'\n"), ("b.json", '\ufeff{"a": 1}'), ("empty.json", ""),
                           ("tsconfig.base.json", "{,}"), (".vscode/settings.json", "{,}"),
                           ("c.json", "// note\n{}"), ("d.json", '{"a": 1} // note'),
                           ("e.md", "````md\n```\n````\n~~~\n```\n~~~\n- item\n\n    ```\n    x\n    ```\n"),
                           ("f.md", "text\n\n    ``` indented code\n"), ("big.py", "(" * 1_000_001),
                           ("g.txt", "```")):
            self.assertIsNone(fast.check(self.write(name, text)), name)

    def test_disabled_and_bad_input(self):
        path = self.write("a.py", "(")
        for name in ("fastcheck", "all"):
            self.assertIsNone(self.message(path, WORKBENCH_DISABLED_HOOKS=name))
        for payload in (b"junk", {}, {"tool_input": {"file_path": str(self.dir / "gone.py")}}):
            self.assertIsNone(self.hook("workbench_fast_check.py", payload))

    def test_each_call_is_quick(self):
        for name, text in (("a.py", "x = 1\n" * 20000), ("b.json", json.dumps(list(range(50000)))),
                           ("c.md", "```\nx\n```\n" * 20000)):
            path, start = self.write(name, text), time.monotonic()
            self.assertIsNone(fast.check(path))
            self.assertLess(time.monotonic() - start, 0.5, name)
        start = time.monotonic()  # one real hook call; process start is slow on Windows
        self.assertIsNone(self.message(path))
        self.assertLess(time.monotonic() - start, 3.0 if os.name == "nt" else 1.0)


class Repeat(Temp):
    def read(self, path, **extra):
        tool_input = {k: extra.pop(k) for k in ("offset", "limit", "pages") if k in extra}
        data = dict({"tool_name": "Read", "session_id": "s-1", "transcript_path": "t",
                     "tool_input": dict(tool_input, file_path=path)}, **extra)
        out = self.hook("workbench_read_guard.py", data)
        return out and out["permissionDecisionReason"]

    def test_denied_once_then_passes_and_rearms(self):
        path = self.write("a.txt", "hello")
        self.assertEqual([self.read(path) for _ in range(4)], [None, guard.REPEAT, None, guard.REPEAT])
        for extra in ({"offset": 1}, {"limit": 1}, {"agent_id": "x"}, {"transcript_path": "u"}):
            self.assertIsNone(self.read(path, **extra), extra)

    def test_changed_file_and_missing_session_pass(self):
        path = self.write("a.txt", "hello")
        self.assertIsNone(self.read(path))
        self.write("a.txt", "hello again")
        self.assertIsNone(self.read(path))
        for _ in range(2):
            self.assertIsNone(self.read(path, session_id=""))
            self.assertIsNone(self.read(str(self.dir / "gone")))

    def test_state_is_bounded_private_and_skips_size_denials(self):
        big = self.write("big.py", "x" * 30000)
        self.assertIn("KB", self.read(big, session_id="../s 2"))
        self.assertFalse((self.dir / "state").exists())
        path = self.write("a.txt", "hello")
        with mock.patch.dict(os.environ, {"WORKBENCH_STATE_DIR": str(self.dir / "state")}):
            for offset in range(205):
                guard.repeat_read({"session_id": "../s 2", "tool_input": {"file_path": path, "offset": offset}})
        state = self.dir / "state" / "reads-s2.json"
        self.assertEqual(len(json.loads(state.read_text())), 200)
        self.assertEqual(os.listdir(state.parent), [state.name])
        if os.name != "nt":
            self.assertEqual((state.stat().st_mode & 0o777, state.parent.stat().st_mode & 0o777), (0o600, 0o700))

    def test_unwritable_state_never_denies(self):
        path = self.write("a.txt", "hello")
        self.write("state", "a file where the folder should be")
        self.assertEqual([self.read(path), self.read(path)], [None, None])


class Dense(Temp):
    def test_repetitive_text_is_refused_whole_only(self):
        text = "same line again\n" * 900
        for name, refused in (("a.txt", True), ("a.xml", True), ("a.py", False), ("a.md", False),
                              ("a.sql", False), ("a.png", False)):
            path = self.write(name, text)
            self.assertEqual(bool(guard.reason({"file_path": path})), refused, name)
            self.assertIsNone(guard.reason({"file_path": path, "offset": 1}), name)
        random.seed(1)
        varied = "".join(random.choice("abcdefghijklmnopqrstuvwxyz \n") for _ in range(14000))
        self.assertIsNone(guard.reason({"file_path": self.write("v.txt", varied)}))
        with mock.patch.object(guard, "active_mode", lambda: "data"):
            self.assertIn("profile or grep first", guard.reason({"file_path": str(self.dir / "a.sql")}))


class Verify(unittest.TestCase):
    def test_looking_around_does_not_count(self):
        for command in ("ls", "dir", "cd a && git status", "cat a.py | grep x; echo pytest", "rg 'a|pytest' .",
                        "git diff | head", "git log && git show", "Get-Content a.py | Select-String x",
                        "Get-ChildItem; Get-Location", "find . -name '*.py'", "python --version",
                        "pip install pytest", "python -m pip install x", "git commit -m 'run; pytest'",
                        "cat <<'EOF' > a\npytest\nEOF", "ls # ; pytest", ""):
            self.assertFalse(stop.verifies(command), command)

    def test_tests_builds_and_scripts_count(self):
        for command in ("pytest -q", "cd a && python -m unittest", "PYTHONUTF8=1 python3 tools/x.py",
                        "$env:PYTHONUTF8=1; python -m unittest", "& 'C:\\Py\\python.exe' a.py", "npm test",
                        "npm run lint", "yarn build", "npx tsc --noEmit", "node a.js", "dotnet test", "go vet ./...",
                        "cargo clippy", "make", "./check.sh", ".\\build.ps1", "bash -c 'pytest'", "uv run mypy .",
                        "ls\npytest 2>&1 | tail -5", "python - <<EOF\nprint(1)\nEOF", "python \"skills/doc_lint.py\" a.md"):
            self.assertTrue(stop.verifies(command), command)

    def test_only_a_check_after_the_edit_clears_it(self):
        def turn(*uses):
            return [{"type": "assistant", "message": {"content": [{"type": "tool_use", "name": n, "input": i}]}}
                    for n, i in uses]
        edit = ("Edit", {"file_path": "a.py"})
        self.assertTrue(stop.unverified(turn(edit, ("Bash", {"command": "git diff"}))))
        self.assertFalse(stop.unverified(turn(edit, ("PowerShell", {"command": "pytest"}))))


if __name__ == "__main__":
    unittest.main()
