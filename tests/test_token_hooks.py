"""Output trimming, read guard and context note: the behaviour added to save tokens."""
import base64
import io
import json
import os
import random
import re
import shutil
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
import workbench_context  # noqa: E402
import workbench_guard  # noqa: E402
import workbench_nudge as nudge  # noqa: E402
import workbench_read_guard as guard  # noqa: E402
import workbench_trim_tests as trim  # noqa: E402


def call_main(path, data, env):
    """Run path's main() in this process (stdin `data`, os.environ = env); returns stdout bytes. A crash raises.
    Same as running the file, minus a new Python start (0.5s+ each on Windows)."""
    import importlib.util
    spec = importlib.util.spec_from_file_location("_inproc_" + Path(path).stem, str(path))
    module = importlib.util.module_from_spec(spec)
    saved = sys.stdin, sys.stdout, sys.argv, os.environ.copy()
    sys.path.insert(0, str(Path(path).parent))
    out = io.BytesIO()
    try:
        os.environ.clear()
        os.environ.update(env)
        sys.stdin = io.TextIOWrapper(io.BytesIO(data), encoding="utf-8")
        sys.stdout = io.TextIOWrapper(out, encoding="utf-8", newline="\n", write_through=True)
        sys.argv = [str(path)]
        spec.loader.exec_module(module)
        if module.main():
            raise AssertionError("main() failed")
        sys.stdout.flush()
        return out.getvalue()
    finally:
        sys.stdin, sys.stdout, sys.argv = saved[:3]
        os.environ.clear()
        os.environ.update(saved[3])


class Trim(unittest.TestCase):
    def rewritten(self, command, mode="bypassPermissions", cwd=None, entry="cli", **extra):
        data = {"permission_mode": mode, "cwd": cwd, "tool_input": dict(extra, command=command)}
        out = call_main(HOOKS / "workbench_trim_tests.py", json.dumps(data).encode(),
                        dict(os.environ, CLAUDE_CODE_ENTRYPOINT=entry))
        return json.loads(out)["hookSpecificOutput"]["updatedInput"]["command"] if out else None

    def test_new_runners_are_wrapped(self):
        for command in ("msbuild App.sln", "MSBuild.exe a.csproj", "dotnet publish -c Release", "ruff check .",
                        "mypy src", "tsc --noEmit", "eslint .", "next build", "npx tsc -p .", "poetry run pytest -q",
                        "uv run mypy .", "uv run python -m pytest", "python3 -m mypy a", "python3 -m ruff check ."):
            self.assertIsNotNone(self.rewritten(command), command)

    def test_wrapper_and_script_runners_are_wrapped(self):
        for command in ("./mvnw test", "mvn -B clean verify", "gradle clean build", "./gradlew check",
                        "npm run lint", "pnpm lint", "yarn run test", "golangci-lint run"):
            self.assertIsNotNone(self.rewritten(command), command)
        for command in ("gradle -t test", "./gradlew build --continuous", "pnpm lint:fix"):
            self.assertIsNone(self.rewritten(command), command)

    def test_watch_help_and_compound_commands_are_left_alone(self):
        for command in ("tsc -w", "tsc -p . --watch", "vitest -w", "jest --watchAll", "eslint . | head",
                        "mypy . && echo ok", "ruff format .", "eslint --help", "pytest --collect-only", "npx prettier ."):
            self.assertIsNone(self.rewritten(command), command)

    def test_headless_is_left_alone_where_it_would_need_a_new_permission(self):
        for mode in ("default", "acceptEdits", "plan", "dontAsk"):
            self.assertIsNone(self.rewritten("npm test", mode=mode, entry="sdk-cli"), mode)
            for entry in ("cli", "claude-desktop") if mode != "dontAsk" else ():  # a person can answer
                self.assertIsNotNone(self.rewritten("npm test", mode=mode, entry=entry), (mode, entry))
        for mode in ("auto", "bypassPermissions"):
            self.assertIsNotNone(self.rewritten("npm test", mode=mode, entry="sdk-cli"), mode)

    def test_background_and_watching_scripts_are_left_alone(self):
        self.assertIsNone(self.rewritten("pytest", run_in_background=True))
        folder = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, folder)
        for script, wraps in (("jest --watch", False), ("vitest", False), ("react-scripts test", False),
                              ("vitest run", True), ("jest --watchAll=false", True), ("jest", True)):
            (folder / "package.json").write_text(json.dumps({"scripts": {"test": script}}))
            for command in ("npm test", "pnpm test", "yarn test"):
                self.assertEqual(bool(self.rewritten(command, cwd=str(folder))), wraps, (command, script))

    def test_log_is_closed_before_it_is_removed(self):
        path = Path(trim.log_path("closedfirst"))
        path.write_bytes(b"short\n")
        opened, closed = [], []

        def tracking(*args, **kwargs):
            opened.append(open(*args, **kwargs))
            return opened[-1]

        with mock.patch.object(trim, "open", tracking, create=True), \
                mock.patch.object(trim.sys, "stdout", mock.Mock(buffer=io.BytesIO())), \
                mock.patch.object(trim.os, "remove", lambda p: (closed.append(opened[0].closed), os.unlink(p))):
            self.assertEqual(trim.report(0, "closedfirst"), 0)
        self.assertEqual((closed, path.exists()), ([True], False))

    @unittest.skipIf(os.name == "nt", "POSIX signals")
    def test_killed_run_has_said_where_its_output_is(self):
        folder = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, folder)
        collector = subprocess.Popen([sys.executable, str(HOOKS / "workbench_trim_tests.py"), "--collect", "cut"],
                                     stdin=subprocess.PIPE, stderr=subprocess.PIPE,
                                     env=dict(os.environ, TMPDIR=str(folder)))
        with collector:
            said = collector.stderr.readline().decode()
            log = Path(re.search(r"so far is in (.*)\]", said).group(1))
            collector.stdin.write(b"partial\n")
            collector.stdin.flush()
            deadline = time.time() + 5
            while log.read_bytes() != b"partial\n" and time.time() < deadline:
                time.sleep(0.02)
            collector.kill()
        self.assertEqual(log.read_bytes(), b"partial\n")

    def test_same_command_is_recognised_after_the_rewrite(self):
        first, second = trim.wrap("pytest -q"), trim.wrap("pytest -q")
        self.assertNotEqual(first, second)  # each run keeps its own log
        items = [{"type": "assistant", "message": {"content": [
                     {"type": "tool_use", "id": "1", "name": "Bash", "input": {"command": first}}]}},
                 {"type": "user", "message": {"content": [
                     {"type": "tool_result", "tool_use_id": "1", "is_error": True, "content": "x"}]}}]
        self.assertTrue(nudge.repeated(items, second, "2"))
        self.assertTrue(nudge.repeated(items, "pytest -q", "2"))
        self.assertFalse(nudge.repeated(items, trim.wrap("pytest -x"), "2"))

    def filtered(self, lines, status):
        out = io.BytesIO()
        trim.filter_output(io.BytesIO("".join(l + "\n" for l in lines).encode()), out, status)
        text = out.getvalue().decode()
        found = re.search(r"full output: (.*)\]", text)
        if found:
            self.addCleanup(os.unlink, found.group(1))
        return text

    def test_success_is_a_short_tail(self):
        text = self.filtered(["error: expected in a test %d" % i for i in range(300)] + ["300 passed"], 0)
        self.assertLessEqual(len(text.splitlines()), 16)
        self.assertIn("300 passed", text)
        self.assertIn("full output:", text)

    def test_failure_keeps_error_lines_and_their_explanation(self):
        lines = ["error[E0308]: mismatched types", "  --> src/main.rs:2:5", "   |", "2  |     x",
                 "a.cs(3,5): error CS0103: no name", "src/a.ts:4:1 - problem",
                 "Traceback (most recent call last):", '  File "a.py", line 1, in <module>', "    boom()",
                 "KeyError: 'k'", "/repo/b.js", "  3:5  error  Unexpected var  no-var"]
        noise = ["ok"] * 120
        text = self.filtered(noise + [x for line in lines for x in (line,)] + noise, 1)
        for line in lines:
            self.assertIn(line, text)

    def test_failure_keeps_file_and_line_anchors(self):
        anchors = ["tests/test_a.py:12: KeyError", "C:\\repo\\test_b.py:7: KeyError",
                   "      at Object.<anonymous> (src/a.test.js:5:18)", " ❯ src/b.test.ts:9:3",
                   "   at N.T.M() in C:\\repo\\T.cs:line 14", "\tat com.x.FooTest.bar(FooTest.java:12)"]
        noise = ["ok"] * 120
        text = self.filtered(noise + [x for a in anchors for x in ("", a)] + noise, 1)
        for anchor in anchors:
            self.assertIn(anchor, text)
        self.assertIn("full output:", text)

    def test_log_is_private_and_exit_code_survives(self):
        for shell in filter(shutil.which, ("bash", "zsh")) if os.name != "nt" else ():
            for code in (0, 3):
                script = "import sys\nfor i in range(300): print(i)\nsys.exit(%d)" % code
                folder = Path(tempfile.mkdtemp())
                self.addCleanup(shutil.rmtree, folder)
                (folder / "s.py").write_text(script)
                result = subprocess.run([shell, "-c", trim.wrap('"%s" s.py' % sys.executable)], cwd=folder,
                                        capture_output=True, env=dict(os.environ, TMPDIR=str(folder)))
                self.assertEqual(result.returncode, code, (shell, result.stderr))
                lines = result.stdout.decode().splitlines()
                self.assertEqual(len(lines), 16 if code == 0 else 81, shell)
                log = next(folder.glob("workbench-*.log"))
                self.assertEqual((log.stat().st_mode & 0o777, len(log.read_bytes().splitlines())), (0o600, 300))

    def test_bytes_that_are_not_utf8_pass_through(self):
        out = io.BytesIO()
        trim.filter_output(io.BytesIO("한글 오류".encode("cp949") + b"\n"), out, 1)
        self.assertEqual(out.getvalue(), "한글 오류".encode("cp949") + b"\n")


class CommandGuard(unittest.TestCase):
    def test_quoted_program_names_are_still_checked(self):
        for command in ('"rm" -rf ~/project', "'rm' -r src", '"git" push --force origin main', '"sudo" rm -rf /'):
            self.assertIsNotNone(workbench_guard.check(command), command)
        for command in ('grep "rm" -r docs', 'git commit -m "sudo" -a'):
            self.assertIsNone(workbench_guard.check(command), command)

    def test_tmpdir_is_exempt_only_when_it_cannot_be_empty(self):
        for command in ("rm -rf $TMPDIR/home", "rm -rf ${TMPDIR}/home"):
            self.assertEqual(workbench_guard.check(command), "recursive delete", command)
        self.assertIsNone(workbench_guard.check('rm -rf "${TMPDIR:?}/build"'))


class ReadGuard(unittest.TestCase):
    def test_generated_files_and_output_folders(self):
        root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, root)
        cases = {"a.min.mjs": True, "api.generated.ts": True, "x.js.map": True, "yarn.lock": True,
                 "app.log.1": True, "dist/a.js": True, "node_modules/p/i.js": True, "build/a.js": True,
                 "src/a.js": False, "builder.py": False}
        for name, blocked in cases.items():
            path = root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("line\n" * 2500)
            self.assertEqual(bool(guard.reason({"file_path": str(path)}, str(root))), blocked, name)
            for extra in ({"limit": 5}, {"offset": 2}, {"allow_large": True}):
                self.assertIsNone(guard.reason(dict(extra, file_path=str(path)), str(root)))
        self.assertFalse(guard.is_noisy("/srv/build/repo/a.py", "/srv/build/repo"))

    def test_very_large_file_is_not_offered_whole(self):
        root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, root)
        (root / "big.py").write_text("x = 1\n" * 200000)
        self.assertIn("very large", guard.reason({"file_path": str(root / "big.py"), "allow_large": False}))


class OpaqueBlob(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.root)
        self.random = random.Random(1)

    def why(self, name, data, **extra):
        (self.root / name).write_bytes(data)
        return guard.reason(dict(extra, file_path=str(self.root / name)))

    def noise(self, size=15000):
        return bytes(self.random.getrandbits(8) for _ in range(size))

    def test_random_bytes_are_refused_whole_only(self):
        for name in ("a.dat", "a.txt", "noext"):
            self.assertIn("opaque data", self.why(name, self.noise()), name)
        for extra in ({"limit": 5}, {"offset": 1}, {"pages": "1"}, {"allow_large": True}):
            self.assertIsNone(self.why("a.dat", self.noise(), **extra), extra)
        self.assertIsNone(self.why("small.dat", self.noise(11000)))

    def test_rendered_files_and_source_are_never_called_opaque(self):
        for name in ("a.png", "a.jpg", "a.jpeg", "a.gif", "a.webp", "a.bmp", "a.pdf", "a.ipynb", "a.PDF", "a.py"):
            self.assertIsNone(self.why(name, self.noise()), name)
        for head in (b"\x89PNG\r\n", b"\xff\xd8\xff\xe0", b"%PDF-1.7", b"RIFF0000WEBP"):
            self.assertIsNone(self.why("noext", head + self.noise()), head)

    def test_korean_and_cjk_prose_and_normal_source_pass(self):
        def words(first, last, per_word):
            text = " ".join("".join(chr(self.random.randrange(first, last)) for _ in range(per_word))
                            for _ in range(2000))
            return text.encode("utf-8")[:19000]

        source = Path(guard.__file__).read_bytes()[:15000]
        readme = (HOOKS.parent.parent / "docs" / "ko" / "23-reference.md").read_bytes()[:19000]
        for name, data in (("ko.txt", words(0xAC00, 0xD7A4, 3)), ("cjk.txt", words(0x4E00, 0x9FFF, 2)),
                           ("readme.rst", readme), ("code.txt", source), ("a.py", source)):
            self.assertIsNone(self.why(name, data), name)

    def test_base64_and_hex_are_not_random_looking(self):
        """One-line dumps are caught by their run length. A known gap: wrapped ones only meet the size limit."""
        wrapped, one_line = base64.encodebytes(self.noise(11000))[:15000], self.noise(7500).hex().encode()
        for data in (wrapped, one_line):
            self.assertLess(guard.info_density(data), guard.BLOB_DENSITY)
        self.assertIsNone(self.why("a.txt", wrapped))
        self.assertIn("unbroken strings", self.why("a.txt", one_line))


class Context(unittest.TestCase):
    def test_advice_gets_firmer_by_tier(self):
        first, step = workbench_context.FIRST, workbench_context.STEP
        notes = [workbench_context.note(first + i * step, 0)[0] for i in range(3)]
        self.assertEqual(len(set(t.split("rereads it.")[1] for t in notes)), 3)
        for text in notes:
            self.assertIn("/handoff", text)
        for prompt in ("계속", "go"):
            self.assertEqual(len({workbench_context.user_message(first + i * step, prompt)[-30:] for i in range(3)}), 3)


if __name__ == "__main__":
    unittest.main()
