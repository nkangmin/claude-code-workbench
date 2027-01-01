"""python3 -m unittest discover -s tests"""
import contextlib
import io
import json
import re
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ.pop("CLAUDE_CODE_ENTRYPOINT", None)  # the trim hook behaves differently under `claude -p`
ROOT = Path(__file__).resolve().parent.parent
sys.dont_write_bytecode = True
sys.path.insert(0, str(ROOT))
import install  # noqa: E402


_SOURCE_BYTES = {}
_real_read_bytes = Path.read_bytes


def _cached_read_bytes(self):
    """The kit's own source files never change during a run: read each once (opens are slow on Windows)."""
    if install.SOURCE in self.parents or install.TEAM_SOURCE in self.parents:
        if self not in _SOURCE_BYTES:
            _SOURCE_BYTES[self] = _real_read_bytes(self)
        return _SOURCE_BYTES[self]
    return _real_read_bytes(self)


def setUpModule():
    patcher = mock.patch.object(Path, "read_bytes", _cached_read_bytes)
    patcher.start()
    unittest.addModuleCleanup(patcher.stop)


def run(folder, *args):
    with contextlib.redirect_stdout(io.StringIO()):
        return install.main(["--claude-dir", str(folder), *args])


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def call_hook(name, data, env=None):
    """Run setup/hooks/<name> main() in this process (stdin `data`, os.environ = env or current); returns stdout text.
    Same as running the file minus a new Python start (0.5s+ each on Windows). A crash raises."""
    import importlib.util
    path = ROOT / "setup" / "hooks" / name
    spec = importlib.util.spec_from_file_location("_inproc_" + path.stem, str(path))
    module = importlib.util.module_from_spec(spec)
    saved = sys.stdin, sys.stdout, sys.argv, os.environ.copy()
    sys.path.insert(0, str(path.parent))
    out = io.BytesIO()
    try:
        if env is not None:
            os.environ.clear()
            os.environ.update(env)
        os.environ.setdefault("CLAUDE_CONFIG_DIR", os.path.join(tempfile.gettempdir(), "workbench-no-config"))  # never the real mode
        raw = data if isinstance(data, bytes) else data.encode("utf-8")
        sys.stdin = io.TextIOWrapper(io.BytesIO(raw), encoding="utf-8")
        sys.stdout = io.TextIOWrapper(out, encoding="utf-8", newline="\n", write_through=True)
        sys.argv = [str(path)]
        spec.loader.exec_module(module)
        try:
            module.main()
        except SystemExit as exc:
            if exc.code not in (None, 0):
                raise
        sys.stdout.flush()
        return out.getvalue().decode("utf-8")
    finally:
        sys.stdin, sys.stdout, sys.argv = saved[:3]
        os.environ.clear()
        os.environ.update(saved[3])
        sys.path.remove(str(path.parent))


def hook(name, command):
    out = call_hook(name, json.dumps({"tool_input": {"command": command, "timeout": 5}}, ensure_ascii=False))
    return json.loads(out)["hookSpecificOutput"] if out.strip() else None


class Installer(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.dir = Path(temp.name)
        self.original = {"theme": "dark", "autoCompactWindow": 300000,
                         "permissions": {"deny": ["Read(secret)"]},
                         "hooks": {"PreToolUse": [{"matcher": "Bash", "hooks": [{"type": "command", "command": "mine"}]}]}}
        (self.dir / "settings.json").write_text(json.dumps(self.original))
        (self.dir / "CLAUDE.md").write_text("my rules\n")

    def test_dry_run_writes_nothing(self):
        before = sorted(self.dir.iterdir())
        run(self.dir, "--lean")
        self.assertEqual(sorted(self.dir.iterdir()), before)
        self.assertEqual(read(self.dir / "settings.json"), self.original)

    def test_keeps_user_values_and_is_idempotent(self):
        run(self.dir, "--apply")
        first = read(self.dir / "settings.json")
        self.assertEqual(first["autoCompactWindow"], 300000)
        self.assertIn("Read(secret)", first["permissions"]["deny"])
        self.assertNotIn("disableBundledSkills", first)
        run(self.dir, "--apply")
        self.assertEqual(read(self.dir / "settings.json"), first)
        self.assertEqual((self.dir / "CLAUDE.md").read_text().count(install.BEGIN), 1)

    def test_uninstall_restores_after_two_installs(self):
        run(self.dir, "--apply")
        run(self.dir, "--apply", "--lean")
        run(self.dir, "--uninstall")
        self.assertEqual(read(self.dir / "settings.json"), self.original)
        self.assertEqual((self.dir / "CLAUDE.md").read_text(), "my rules\n")
        self.assertEqual(list((self.dir / "hooks").iterdir()), [])

    def test_uninstall_leaves_values_changed_later(self):
        run(self.dir, "--apply", "--lean")
        settings = read(self.dir / "settings.json")
        settings["outputStyle"] = "default"
        (self.dir / "settings.json").write_text(json.dumps(settings))
        run(self.dir, "--uninstall")
        self.assertEqual(read(self.dir / "settings.json")["outputStyle"], "default")

    def test_invalid_json_and_foreign_hook_are_not_touched(self):
        (self.dir / "settings.json").write_text("{broken")
        with self.assertRaises(SystemExit):
            run(self.dir, "--apply")
        self.assertEqual((self.dir / "settings.json").read_text(), "{broken")
        (self.dir / "settings.json").write_text("{}")
        (self.dir / "hooks").mkdir()
        (self.dir / "hooks" / "workbench_guard.py").write_text("mine")
        with self.assertRaises(SystemExit):
            run(self.dir, "--apply")
        self.assertEqual((self.dir / "settings.json").read_text(), "{}")


    def test_windows_commands_install_and_uninstall(self):
        with mock.patch.object(install, "WINDOWS", True):
            run(self.dir, "--apply")
            settings = read(self.dir / "settings.json")
            groups = settings["hooks"]["PreToolUse"][1:]
            self.assertEqual([g["matcher"] for g in groups], ["Bash|PowerShell", "Read|Grep|Glob", "Edit|Write|MultiEdit|NotebookEdit"])
            for group in groups:
                handler = group["hooks"][0]
                self.assertEqual(handler["command"], Path(sys.executable).as_posix())
                self.assertTrue(Path(handler["args"][0]).is_file())
            self.assertNotIn("statusLine", settings)
            run(self.dir, "--apply")
            self.assertEqual(read(self.dir / "settings.json"), settings)
            run(self.dir, "--uninstall")
        self.assertEqual(read(self.dir / "settings.json"), self.original)

    def test_uninstall_reads_first_version_manifest(self):
        record = {"values": [], "items": [], "hooks": ["old"], "files": {}, "md": None}
        (self.dir / install.MANIFEST).write_text(json.dumps(record))
        settings = dict(self.original, hooks={"PreToolUse": [
            {"matcher": "Bash", "hooks": [{"type": "command", "command": "old"}]}, *self.original["hooks"]["PreToolUse"]]})
        (self.dir / "settings.json").write_text(json.dumps(settings))
        run(self.dir, "--uninstall")
        self.assertEqual(read(self.dir / "settings.json"), self.original)


    def test_check_reports_drift(self):
        self.assertEqual(run(self.dir, "--check"), 1)  # not installed
        run(self.dir, "--apply")
        self.assertEqual(run(self.dir, "--check"), 0)
        (self.dir / "hooks" / "workbench_nudge.py").write_text("old")
        self.assertEqual(run(self.dir, "--check"), 1)

    def test_new_events_and_opt_in_stop_gate(self):
        run(self.dir, "--apply")
        hooks = read(self.dir / "settings.json")["hooks"]
        self.assertEqual(hooks["PostToolUseFailure"][0]["matcher"], "Bash")
        self.assertEqual(hooks["SessionStart"][0]["matcher"], "startup|clear|compact")
        self.assertNotIn("workbench_stop.py", json.dumps(hooks))  # only the brain's silent log runs at Stop
        run(self.dir, "--apply", "--stop-gate")
        self.assertNotIn("matcher", read(self.dir / "settings.json")["hooks"]["Stop"][0])
        self.assertIn("workbench_stop.py", json.dumps(read(self.dir / "settings.json")["hooks"]["Stop"]))
        run(self.dir, "--uninstall")
        self.assertEqual(read(self.dir / "settings.json"), self.original)


class RulesUpgrade(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.dir = Path(temp.name)
        self.user = "# mine\r\nkeep this\r\n"
        (self.dir / "CLAUDE.md").write_bytes(self.user.encode())
        run(self.dir, "--apply", "--lang", "ko")
        self.manifest = self.dir / install.MANIFEST
        self.record = read(self.manifest)

    def age(self, edit=False):
        md_path = self.dir / "CLAUDE.md"
        old = self.record["md"].replace("\n", "\r\n")
        older = old.replace(install.END, "old rule 한국어\r\n" + install.END)
        text = md_path.read_bytes().decode()
        md_path.write_bytes(text.replace(old, older).encode())
        self.record["md"] = older.replace("\r\n", "\n")
        self.manifest.write_text(json.dumps(self.record))
        if edit:
            md_path.write_bytes(md_path.read_bytes().replace(b"old rule", b"my edit"))

    def test_unedited_old_block_is_updated_and_uninstall_restores(self):
        self.age()
        run(self.dir, "--apply")
        text = (self.dir / "CLAUDE.md").read_bytes().decode()
        self.assertIn("<!-- workbench:modes -->", text)
        self.assertNotIn("old rule", text)
        self.assertTrue(text.startswith(self.user))
        self.assertEqual(run(self.dir, "--check"), 0)
        run(self.dir, "--uninstall")
        self.assertEqual((self.dir / "CLAUDE.md").read_bytes().decode(), self.user)

    def test_hand_edited_block_is_kept(self):
        self.age(edit=True)
        before = (self.dir / "CLAUDE.md").read_bytes()
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            install.main(["--claude-dir", str(self.dir), "--apply"])
        self.assertEqual((self.dir / "CLAUDE.md").read_bytes(), before)
        self.assertIn("was kept", out.getvalue())


class RoundTrip(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.dir = Path(temp.name) / "claude"
        self.dir.mkdir()
        self.outside = Path(temp.name) / "dotfiles"
        self.outside.mkdir()

    @unittest.skipIf(os.name == "nt", "symlinks need privileges on Windows")
    def test_symlinks_survive_apply_and_uninstall(self):
        for name, text in (("settings.json", "{}"), ("CLAUDE.md", "")):
            (self.outside / name).write_text(text)
            (self.dir / name).symlink_to(self.outside / name)
        run(self.dir, "--apply")
        for name in ("settings.json", "CLAUDE.md"):
            self.assertTrue((self.dir / name).is_symlink(), name)
        self.assertIn(install.BEGIN, (self.outside / "CLAUDE.md").read_text(encoding="utf-8"))
        self.assertIn("hooks", read(self.outside / "settings.json"))
        run(self.dir, "--uninstall")
        for name in ("settings.json", "CLAUDE.md"):
            self.assertTrue((self.dir / name).is_symlink(), name)
        self.assertEqual((self.outside / "CLAUDE.md").read_bytes(), b"")
        self.assertEqual(read(self.outside / "settings.json"), {})

    def test_missing_files_stay_missing(self):
        run(self.dir, "--apply")
        run(self.dir, "--apply")
        run(self.dir, "--uninstall")
        self.assertFalse((self.dir / "settings.json").exists())
        self.assertFalse((self.dir / "CLAUDE.md").exists())

    def test_claude_md_comes_back_byte_identical(self):
        for original in (b"", b"    indented\n", b"no newline", b"two\n\n\n\n", b"  \n", b"a\r\nb\r\n",
                         b"\xef\xbb\xbfbom\n"):
            (self.dir / "CLAUDE.md").write_bytes(original)
            run(self.dir, "--apply")
            self.assertEqual(run(self.dir, "--check"), 0, original)
            run(self.dir, "--uninstall")
            self.assertEqual((self.dir / "CLAUDE.md").read_bytes(), original)

    def test_text_added_after_the_block_stays_on_its_own_line(self):
        (self.dir / "CLAUDE.md").write_bytes(b"mine")
        run(self.dir, "--apply")
        with (self.dir / "CLAUDE.md").open("ab") as handle:
            handle.write(b"later\n")
        run(self.dir, "--uninstall")
        self.assertEqual((self.dir / "CLAUDE.md").read_bytes(), b"mine\nlater\n")


class Team(unittest.TestCase):
    def test_agents_install_check_and_uninstall(self):
        folder = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, folder)
        (folder / "agents").mkdir()
        (folder / "agents" / "mine.md").write_text("keep me")
        self.assertEqual(run(folder, "--apply", "--agents"), 0)
        for key in install.TEAM:
            self.assertEqual((folder / key).read_bytes(), (install.TEAM_SOURCE / key).read_bytes(), key)
        self.assertEqual(run(folder, "--check"), 0)
        (folder / "agents" / "scout.md").write_text("edited")
        self.assertEqual(run(folder, "--check"), 1)
        (folder / "agents" / "scout.md").write_bytes((install.TEAM_SOURCE / "agents/scout.md").read_bytes())
        self.assertEqual(run(folder, "--uninstall"), 0)
        self.assertFalse((folder / "skills" / "orchestrate").exists())
        self.assertEqual([p.name for p in (folder / "agents").iterdir()], ["mine.md"])

    def test_an_agent_parked_by_a_mode_switch_is_still_managed(self):
        folder = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, folder)
        self.assertEqual(run(folder, "--apply", "--agents"), 0)
        (folder / "agents-off").mkdir()
        (folder / "agents" / "debugger.md").rename(folder / "agents-off" / "debugger.md")
        self.assertEqual(run(folder, "--check"), 0)
        self.assertEqual(run(folder, "--apply"), 0)
        self.assertFalse((folder / "agents" / "debugger.md").exists())
        self.assertEqual(run(folder, "--uninstall"), 0)
        self.assertFalse((folder / "agents-off" / "debugger.md").exists())

    def test_identical_file_already_there_survives_uninstall(self):
        folder = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, folder)
        (folder / "agents").mkdir()
        own = folder / "agents" / "reviewer.md"
        own.write_bytes((install.TEAM_SOURCE / "agents/reviewer.md").read_bytes())
        self.assertEqual(run(folder, "--apply", "--agents"), 0)
        self.assertEqual(run(folder, "--uninstall"), 0)
        self.assertTrue(own.exists())
        self.assertFalse((folder / "agents" / "scout.md").exists())

    def test_unknown_manifest_keys_are_ignored(self):
        folder = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, folder)
        self.assertEqual(run(folder, "--apply", "--agents"), 0)
        outside = folder.parent / ("outside-%s.md" % folder.name)
        outside.write_text("x")
        self.addCleanup(outside.unlink)
        manifest = folder / install.MANIFEST
        record = json.loads(manifest.read_text())
        record["files"]["agents/gone.md"] = "0"
        record["files"]["../" + outside.name] = install.digest(outside)
        manifest.write_text(json.dumps(record))
        self.assertEqual(run(folder, "--check"), 0)
        self.assertEqual(run(folder, "--uninstall"), 0)
        self.assertTrue(outside.exists())

    def test_plugin_copies_match_the_template(self):
        setup = Path(install.__file__).resolve().parent / "setup"
        for key in install.TEAM:
            self.assertEqual((setup / key).read_bytes(), (install.TEAM_SOURCE / key).read_bytes(), key)

    def test_without_agents_flag_nothing_is_copied(self):
        folder = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, folder)
        self.assertEqual(run(folder, "--apply"), 0)
        self.assertFalse((folder / "agents").exists())


class ReadGuard(unittest.TestCase):
    def run_guard(self, tool_input, env=None):
        out = call_hook("workbench_read_guard.py", json.dumps({"tool_input": tool_input}), dict(os.environ, **(env or {})))
        return json.loads(out)["hookSpecificOutput"] if out.strip() else None

    def test_large_whole_file_read_is_sent_back(self):
        folder = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, folder)
        big, small, image = folder / "log.txt", folder / "a.py", folder / "shot.png"
        big.write_text("x" * 99 + "\n" * 1 + ("line\n" * 6000))
        small.write_text("print(1)\n")
        image.write_bytes(b"\0" * 50000)
        verdict = self.run_guard({"file_path": str(big)})
        self.assertEqual(verdict["permissionDecision"], "deny")
        self.assertIn("offset and limit", verdict["permissionDecisionReason"])
        for allowed in ({"file_path": str(big), "limit": 50}, {"file_path": str(big), "offset": 10},
                        {"file_path": str(small)}, {"file_path": str(image)}, {"file_path": str(folder / "missing")}):
            self.assertIsNone(self.run_guard(allowed), allowed)
        self.assertIsNone(self.run_guard({"file_path": str(big)}, {"WORKBENCH_DISABLED_HOOKS": "read"}))
        self.assertEqual(self.run_guard({"file_path": str(big), "limit": None})["permissionDecision"], "deny")
        for allowed in ({"file_path": str(big), "pages": "1"}, {"file_path": str(folder)}, {"file_path": str(folder / "x.IPYNB")}):
            self.assertIsNone(self.run_guard(allowed), allowed)
        for value in ("all", "nudge,read"):
            self.assertIsNone(self.run_guard({"file_path": str(big)}, {"WORKBENCH_DISABLED_HOOKS": value}))
        broken = subprocess.run([sys.executable, str(ROOT / "setup" / "hooks" / "workbench_read_guard.py")],
                                input="not json", capture_output=True, text=True)
        self.assertEqual((broken.returncode, broken.stdout), (0, ""))


class OutputReplay(unittest.TestCase):
    def test_estimate(self):
        sys.path.insert(0, str(ROOT / "tools"))
        import output_replay
        log = [json.dumps({"message": {"content": [
            {"type": "tool_use", "id": "1", "name": "Read", "input": {"file_path": "a"}},
            {"type": "tool_use", "id": "2", "name": "Read", "input": {"file_path": "b", "limit": 9}},
            {"type": "tool_use", "id": "3", "name": "WebFetch", "input": {}},
            {"type": "tool_use", "id": "4", "name": "mcp__x__y", "input": {}},
            {"type": "tool_use", "id": "5", "name": "Read", "input": {"file_path": "c", "limit": None}},
            {"type": "tool_use", "id": "6", "name": "Read", "input": {"file_path": "n.ipynb"}}]}}),
            json.dumps({"message": {"content": [
                {"type": "tool_result", "tool_use_id": "1", "content": "x" * 30000},
                {"type": "tool_result", "tool_use_id": "2", "content": [{"type": "text", "text": "y" * 30000}]},
                {"type": "tool_result", "tool_use_id": "3", "content": "z" * 5000},
                {"type": "tool_result", "tool_use_id": "4", "content": "w" * 10},
                {"type": "tool_result", "tool_use_id": "5", "content": "v" * 30000},
                {"type": "tool_result", "tool_use_id": "6", "content": "u" * 30000}]}}), "not json"]
        per, total, read_cut, web_cut = output_replay.estimate(output_replay.results(log))
        self.assertEqual((per["Read"], per["WebFetch"], per["mcp"], total), (120000, 5000, 10, 125010))
        self.assertEqual((read_cut, web_cut), (56000, 3500))


class ContextNote(unittest.TestCase):
    def test_levels_and_transcript(self):
        sys.path.insert(0, str(ROOT / "setup" / "hooks"))
        import workbench_context as c
        self.assertEqual(c.note(99999, 0), (None, 0))
        text, level = c.note(120000, 0)
        self.assertIn("120k", text)
        self.assertEqual(level, 100000)
        self.assertEqual(c.note(149999, 100000), (None, 100000))
        self.assertEqual(c.note(151000, 100000)[1], 150000)
        self.assertEqual(c.note(5000, 150000), (None, 0))  # after /clear it starts over
        lines = [json.dumps({"message": {"usage": {"input_tokens": n}}}) for n in (130000, 0)]
        self.assertEqual(c.context_tokens(lines), 130000)  # a 0-usage reply after an error is skipped
        usage = lambda n, side=False: json.dumps({"isSidechain": side, "message": {"usage": {
            "input_tokens": 1, "cache_read_input_tokens": n, "cache_creation_input_tokens": 9}}})
        self.assertEqual(c.context_tokens([usage(100), "garbage \"usage\"", usage(500), usage(9000, True)]), 510)

    def test_hook_speaks_once_per_level(self):
        folder = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, folder)
        transcript = folder / "t.jsonl"
        transcript.write_text(json.dumps({"message": {"usage": {"input_tokens": 130000}}}) + "\n")
        session = "test-" + "".join(c for c in folder.name if c.isalnum())  # the hook keeps only these
        payload = json.dumps({"transcript_path": str(transcript), "session_id": session})
        run = lambda env=None: call_hook("workbench_context.py", payload,
                                         dict(os.environ, WORKBENCH_STATE_DIR=str(folder), **(env or {})))
        first = json.loads(run())["hookSpecificOutput"]
        self.assertEqual(first["hookEventName"], "UserPromptSubmit")
        self.assertIn("/handoff", first["additionalContext"])
        self.assertEqual(run(), "")
        self.assertEqual(run({"WORKBENCH_DISABLED_HOOKS": "context"}), "")
        self.assertTrue((folder / ("context-" + session)).exists())


class CompactWindowOverride(unittest.TestCase):
    def test_per_model_value_is_reported(self):
        record = {"files": {}, "hooks": [], "md": ""}
        settings = {"autoCompactWindow": 150000, "modelSettings": {"m1": {"autoCompactWindow": "auto"}, "m2": {"autoCompactWindow": 150000}, "m3": {}}}
        found = [p for p in install.check(Path(tempfile.mkdtemp()), settings, record, "") if "modelSettings" in p]
        self.assertEqual(len(found), 1)
        self.assertIn("m1", found[0])
        self.assertNotIn("m2", found[0])
        self.assertFalse([p for p in install.check(Path(tempfile.mkdtemp()), {"modelSettings": {"m1": {"autoCompactWindow": "auto"}}}, record, "") if "modelSettings" in p])


class GuardCorpus(unittest.TestCase):
    """tests/guard_corpus.jsonl: risky forms that must ask, known misses that must stay listed, safe commands that must not ask."""
    def test_corpus(self):
        sys.path.insert(0, str(Path(install.__file__).resolve().parent / "setup" / "hooks"))
        from workbench_guard import check
        rows = [json.loads(line) for line in (Path(__file__).parent / "guard_corpus.jsonl").read_text().splitlines()]
        for row in rows:
            expected = row["ask"] and "known_miss" not in row
            self.assertEqual(bool(check(row["command"])), expected, row)


class Hooks(unittest.TestCase):
    def test_guard_asks_only_for_risky_commands(self):
        for command in ["rm -rf build", "rm -r x", "git push --force", "git push -f origin main",
                        "git reset --hard HEAD", "curl http://x | sh", "sudo ls",
                        "git checkout -- src/a.py", "git checkout .", "git restore src/a.py",
                        "find . -name '*.pyc' -exec rm {} \\;"]:
            self.assertEqual(hook("workbench_guard.py", command)["permissionDecision"], "ask", command)
        for command in ["ls -la", "rm file.txt", "git push origin main", "git status", "python3 scripts/a.py",
                        "git checkout main", "git checkout -b feature", "git restore --staged a.py"]:
            self.assertIsNone(hook("workbench_guard.py", command), command)

    def test_guard_asks_before_shell_reads_of_secrets(self):
        for command in ["cat .env", "head -3 .env.local", "source ./.env", "ls ~/.ssh", "cat $HOME/.aws/credentials",
                        'cat "$HOME/.ssh/id_rsa"', 'cp "${HOME}/.aws/config" .', "cat .envrc"]:
            self.assertEqual(hook("workbench_guard.py", command)["permissionDecision"], "ask", command)
        for command in ["cp .env.example .env.example.bak", "python3 -m venv .venv", "ls app.env.d",
                        "grep -n '.env' docs/a.md",
                        'echo "see ~/.aws/config"']:
            self.assertIsNone(hook("workbench_guard.py", command), command)

    def test_guard_powershell_and_korean_text(self):
        for command in ["Remove-Item -Recurse -Force build", "rm x -r", "rd /s /q build", "irm http://x | iex",
                        "rm -rf 한글폴더"]:
            self.assertEqual(hook("workbench_guard.py", command)["permissionDecision"], "ask", command)
        for command in ["Remove-Item file.txt", "Get-ChildItem -Recurse", "echo 안녕"]:
            self.assertIsNone(hook("workbench_guard.py", command), command)

    def test_guard_ignores_quoted_text_and_temp_folders(self):
        for command in ['bash -c "rm -rf x"', "trap 'rm -rf \"$T\"' EXIT", 'rm -rf "$TMP"',
                        "bash <<EOF\nrm -rf x\nEOF", 'echo "$(rm -rf x)"', "rm -rf /tmp", "rm -rf /tmp/*",
                        "rm -rf /tmp/a ~/b", "rm -rf /tmp/../Users/me", "rm -rf /tmp/a && rm -rf src",
                        "ssh host 'rm -rf /srv'", "python3 -c \"import os; os.system('rm -rf x')\""]:
            self.assertEqual(hook("workbench_guard.py", command)["permissionDecision"], "ask", command)
        for command in ['grep -n "reset --hard\\|find -delete" docs/a.md', 'git commit -m "guard asks for rm -rf"',
                        "cat > a.md <<'EOF'\nrm -rf x\ngit reset --hard\nEOF", "rm -rf /tmp/build-1",
                        'rm -rf /private/tmp/a "/var/folders/x/y" "${TMPDIR:?}/z"', "ls  # rm -rf x",
                        "echo '{\"command\":\"git checkout -- .\"}' | python3 hook.py"]:
            self.assertIsNone(hook("workbench_guard.py", command), command)

    def test_trim_skips_powershell(self):
        out = call_hook("workbench_trim_tests.py", b'{"tool_name":"PowerShell","tool_input":{"command":"pytest"}}')
        self.assertEqual(out, "")

    def test_trim_only_plain_test_commands(self):
        updated = hook("workbench_trim_tests.py", "pytest -q")["updatedInput"]
        self.assertTrue(updated["command"].startswith("set -o pipefail; pytest -q 2>&1 | "), updated)
        self.assertTrue(updated["command"].endswith("--filter"), updated)
        self.assertEqual(updated["timeout"], 5)
        for command in ["pytest; ls", "pytest | head", "python3 x.py", "pytest $(x)", "pytest\nls", "pytestx"]:
            self.assertIsNone(hook("workbench_trim_tests.py", command), command)

    def log(self, *items):
        path = Path(tempfile.mkdtemp()) / "s.jsonl"
        self.addCleanup(lambda: path.unlink() or path.parent.rmdir())
        path.write_text("".join(json.dumps(i) + "\n" for i in items))
        return str(path)

    def call(self, name, data, env=None):
        return call_hook(name, json.dumps(data), env)

    def test_nudge_after_three_failures_in_a_row(self):
        def bash(n, error):
            return [{"type": "assistant", "message": {"content": [{"type": "tool_use", "id": n, "name": "Bash"}]}},
                    {"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": n, "is_error": error}]}}]
        two = self.log(*bash("a", True), *bash("b", False), *bash("c", True), *bash("d", True))
        one = self.log(*bash("c", True), *bash("b", False), *bash("d", True))
        out = self.call("workbench_nudge.py", {"tool_name": "Bash", "tool_use_id": "e", "transcript_path": two})
        self.assertIn("3 Bash calls in a row", json.loads(out)["hookSpecificOutput"]["additionalContext"])
        self.assertEqual(self.call("workbench_nudge.py", {"tool_name": "Bash", "tool_use_id": "e", "transcript_path": one}), "")
        env = dict(os.environ, WORKBENCH_DISABLED_HOOKS="guard,nudge")
        self.assertEqual(self.call("workbench_nudge.py", {"tool_name": "Bash", "tool_use_id": "e", "transcript_path": two}, env), "")

    def test_stop_gate_blocks_once_for_unverified_code_edits(self):
        def use(name, **inp):
            return {"type": "assistant", "message": {"content": [{"type": "tool_use", "name": name, "input": inp}]}}
        ask = {"type": "user", "message": {"content": "fix it"}}
        code = self.log(ask, use("Bash", command="ls"), use("Edit", file_path="a.py"))
        tested = self.log(ask, use("Edit", file_path="a.py"), use("Bash", command="pytest"))
        notes = self.log(ask, use("Edit", file_path="README.md"))
        earlier = self.log(use("Edit", file_path="a.py"), ask, use("Read", file_path="a.py"))
        cfg = Path(tempfile.mkdtemp())  # an empty config dir: the live ~/.claude mode must not leak in
        self.addCleanup(shutil.rmtree, cfg)
        env = dict(os.environ, CLAUDE_CONFIG_DIR=str(cfg))
        self.assertEqual(self.call("workbench_stop.py", {"transcript_path": code}, env), "")  # default mode: gate off
        (cfg / "mode").write_text("coding\n", encoding="utf-8")
        self.assertEqual(json.loads(self.call("workbench_stop.py", {"transcript_path": code}, env))["decision"], "block")
        self.assertEqual(self.call("workbench_stop.py", {"transcript_path": code, "stop_hook_active": True}, env), "")
        for path in (tested, notes, earlier):
            self.assertEqual(self.call("workbench_stop.py", {"transcript_path": path}, env), "")

    def test_compact_reinjects_progress_file_only(self):
        folder = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, folder)
        env = {k: v for k, v in os.environ.items() if k != "CLAUDE_PROJECT_DIR"}
        self.assertEqual(self.call("workbench_compact.py", {"cwd": str(folder)}, env), "")
        (folder / "PLAN.md").write_text("step 2 of 5\n" + "x" * 9000)
        cfg = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, cfg)
        (cfg / ".claude.json").write_text(json.dumps({"projects": {folder.resolve().as_posix(): {"hasTrustDialogAccepted": True}}}), encoding="utf-8")
        env = dict(env, CLAUDE_CONFIG_DIR=str(cfg))
        out = self.call("workbench_compact.py", {"cwd": str(folder)}, env)
        self.assertTrue(out.startswith("Progress file PLAN.md"))
        self.assertLess(len(out), 10000)

    def test_eval_mine_and_scores(self):
        sys.path.insert(0, str(ROOT / "tools"))
        import eval_mine
        import eval_run
        say = [{"type": "user", "message": {"content": t}} for t in ("fix the bug", "아니 다시 해", "thanks")]
        found = list(eval_mine.candidates(say, "s"))
        self.assertEqual([(c["kind"], c["task"]) for c in found], [("corrected", "fix the bug")])
        self.assertEqual(eval_run.scores({"a": [True, True], "b": [True, False], "c": [False, False]}), (2 / 3, 1 / 3))
        answer = json.dumps({"total_cost_usd": 0.5, "num_turns": 7, "modelUsage": {
            "m1": {"inputTokens": 10, "outputTokens": 5, "cacheReadInputTokens": 100, "cacheCreationInputTokens": 20},
            "m2": {"inputTokens": 1, "outputTokens": 2}}})
        usage = eval_run.usage_of(answer)
        self.assertEqual((usage["tokens"], usage["output"], usage["cost"], usage["turns"], usage["models"]),
                         (138, 7, 0.5, 7, ["m1", "m2"]))
        self.assertIsNone(eval_run.usage_of("timeout"))
        self.assertEqual(eval_run.summary([(True, usage), (False, None), (True, dict(usage, tokens=62, cost=0.1))]),
                         (100, 0.3, 7.0))
        plain = eval_run.claude_command("do it", "haiku")
        self.assertNotIn("--setting-sources", plain)
        self.assertEqual(plain[plain.index("--model") + 1], "haiku")
        bare = eval_run.claude_command("do it", vanilla=True)
        self.assertEqual(bare[bare.index("--setting-sources") + 1], "project,local")
        self.assertNotIn("--model", bare)


class PublishScan(unittest.TestCase):
    def test_local_path_rule_skips_placeholder_names(self):
        sys.path.insert(0, str(ROOT / "templates" / "agent-pipeline" / "scripts"))
        import publish as scanner
        home = "/" + "Users/"
        for text in [home + "alice/x", "/home/" + "bob", home + "mead/x"]:
            self.assertTrue(scanner.findings("a.txt", text), text)
        for text in [home + "you/x", "rm -rf /tmp/.." + home + "me", "/home/" + "me/"]:
            self.assertFalse(scanner.findings("a.txt", text), text)


class Robustness(unittest.TestCase):
    def setUp(self):
        temp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, temp, True)
        self.dir = Path(temp)

    def files(self):
        return sorted(str(p) for p in self.dir.rglob("*"))

    def test_non_utf8_claude_md_refused_in_every_mode(self):
        (self.dir / "CLAUDE.md").write_bytes("한글 규칙\n".encode("cp949"))
        before = self.files()
        for mode in ("--apply", "--check", "--uninstall"):
            with self.assertRaises(SystemExit) as e:
                run(self.dir, mode)
            self.assertIn("not UTF-8; nothing changed", str(e.exception))
        self.assertEqual(self.files(), before)
        self.assertEqual((self.dir / "CLAUDE.md").read_bytes(), "한글 규칙\n".encode("cp949"))

    def test_quoted_markers_in_prose_are_not_a_block(self):
        prose = "Docs say `%s` starts and `%s` ends the block.\n" % (install.BEGIN, install.END)
        (self.dir / "CLAUDE.md").write_text(prose, encoding="utf-8")
        run(self.dir, "--apply")
        md = (self.dir / "CLAUDE.md").read_text(encoding="utf-8")
        self.assertTrue(md.startswith(prose))
        self.assertTrue(install.has_block(md))
        self.assertEqual(run(self.dir, "--check"), 0)

    def test_read_only_files_refuse_cleanly_and_rerun_works(self):
        for name in ("CLAUDE.md", "settings.json"):
            path = self.dir / name
            path.write_text("x\n" if name == "CLAUDE.md" else "{}", encoding="utf-8")
            os.chmod(path, stat.S_IREAD)
            self.addCleanup(os.chmod, path, stat.S_IWRITE | stat.S_IREAD)
            before = self.files()
            with self.assertRaises(SystemExit) as e:
                run(self.dir, "--apply")
            self.assertIn("read-only", str(e.exception))
            self.assertEqual(self.files(), before)  # no hooks, backups, manifest or .tmp
            os.chmod(path, stat.S_IWRITE | stat.S_IREAD)
        self.assertEqual(run(self.dir, "--apply"), 0)
        self.assertEqual(run(self.dir, "--check"), 0)

    def test_stale_read_only_tmp_does_not_break_write(self):
        tmp = self.dir / "settings.json.tmp"
        tmp.write_text("old")
        os.chmod(tmp, stat.S_IREAD)
        install.write(self.dir / "settings.json", "{}")
        self.assertFalse(tmp.exists())
        self.assertEqual((self.dir / "settings.json").read_text(), "{}")

    def test_other_interpreter_is_replaced_in_place_not_duplicated(self):
        run(self.dir, "--apply")
        path = self.dir / "settings.json"
        data = read(path)
        for groups in data["hooks"].values():
            for group in groups:
                for h in group["hooks"]:
                    if "args" in h:
                        h["command"] = "C:/fake/venv-one/python.exe"
                    else:
                        h["command"] = h["command"].replace("python3", "/fake/venv-one/python", 1)
        path.write_text(json.dumps(data), encoding="utf-8")
        self.assertEqual(run(self.dir, "--check"), 1)  # interpreter does not exist
        run(self.dir, "--apply")
        after = read(path)
        keys = [install.script_key(h) for groups in after["hooks"].values() for g in groups for h in g["hooks"]]
        self.assertEqual(len(keys), len(install.EVENTS))
        self.assertNotIn("venv-one", json.dumps(after))
        self.assertEqual(run(self.dir, "--check"), 0)

    def test_duplicate_handlers_are_flagged_by_check_and_doctor(self):
        run(self.dir, "--apply")
        path = self.dir / "settings.json"
        data = read(path)
        first = data["hooks"]["PreToolUse"][0]
        second = json.loads(json.dumps(first))
        second["hooks"][0]["command"] = re.sub(r'^("[^"]*"|\S+)', "/fake/other/python", second["hooks"][0]["command"])
        data["hooks"]["PreToolUse"].append(second)
        path.write_text(json.dumps(data), encoding="utf-8")
        self.assertEqual(run(self.dir, "--check"), 1)
        self.assertTrue(any("registered 2 times" in p for p in install.hook_problems(data)))
        run(self.dir, "--apply")
        self.assertEqual(run(self.dir, "--check"), 0)

    def test_lost_manifest_is_readopted(self):
        run(self.dir, "--apply")
        (self.dir / install.MANIFEST).unlink()
        run(self.dir, "--apply")
        record = read(self.dir / install.MANIFEST)
        self.assertEqual(set(record["files"]), set(install.HOOKS))
        self.assertTrue(record["hooks"] and record["md"])
        self.assertEqual(run(self.dir, "--check"), 0)
        run(self.dir, "--uninstall")
        self.assertFalse((self.dir / "hooks" / install.HOOKS[0]).exists())
        self.assertNotIn(install.BEGIN, (self.dir / "CLAUDE.md").read_text(encoding="utf-8") if (self.dir / "CLAUDE.md").exists() else "")

    def test_lost_manifest_still_refuses_edited_hook(self):
        run(self.dir, "--apply")
        (self.dir / install.MANIFEST).unlink()
        hook_file = self.dir / "hooks" / install.HOOKS[0]
        hook_file.write_text("# mine\n")
        with self.assertRaises(SystemExit):
            run(self.dir, "--apply")
        self.assertEqual(hook_file.read_text(), "# mine\n")


if __name__ == "__main__":
    unittest.main()
