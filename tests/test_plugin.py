"""Plugin structure, the new hooks and the /start scan."""
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
SETUP, TEMPLATE = ROOT / "setup", ROOT / "templates" / "basic" / ".claude"
sys.dont_write_bytecode = True
for folder in (ROOT, SETUP / "hooks", SETUP / "skills" / "start"):
    sys.path.insert(0, str(folder))
import install  # noqa: E402
import workbench_context  # noqa: E402
import workbench_nudge  # noqa: E402
import workbench_read_guard  # noqa: E402
import workbench_scope  # noqa: E402
import workbench_trim_tests as trim  # noqa: E402
import scan  # noqa: E402


def run_hook(name, data, env=None):
    return subprocess.run([sys.executable, str(SETUP / "hooks" / name)], input=json.dumps(data).encode(),
                          capture_output=True, env=dict(os.environ, **(env or {})), check=True).stdout.decode("utf-8")


def temp_dir(case):
    folder = Path(tempfile.mkdtemp())
    case.addCleanup(shutil.rmtree, folder)
    return folder


def frontmatter(path):
    block = path.read_text(encoding="utf-8").split("---\n")[1]
    return dict(line.split(": ", 1) for line in block.strip().splitlines())


class Structure(unittest.TestCase):
    def test_every_agent_and_skill_is_installed_and_synced(self):
        everything = set(install.TEAM + install.MODES)
        for base, want in ((TEMPLATE, everything), (SETUP, {n for n in everything if n.isascii()})):
            found = {p.relative_to(base).as_posix() for folder in ("agents", "skills")
                     for p in (base / folder).rglob("*") if p.is_file() and "__pycache__" not in p.parts}
            self.assertEqual(found, want, base)

    def test_agents_have_model_turn_limit_and_reply_limit(self):
        for path in (SETUP / "agents").glob("*.md"):
            meta = frontmatter(path)
            self.assertEqual(meta["name"], path.stem)
            self.assertIn(meta["model"], ("haiku", "sonnet", "opus"), path.name)
            self.assertGreater(int(meta["maxTurns"]), 0, path.name)
            self.assertRegex(path.read_text(encoding="utf-8"), r"(?i)at most \d+", path.name)

    def test_frontmatter_values_with_colons_are_quoted(self):
        for path in [*SETUP.glob("agents/*.md"), *SETUP.glob("skills/*/SKILL.md")]:
            for key, value in frontmatter(path).items():
                if ": " in value:
                    self.assertIn(value[0], "\"'", f"{path.name}: {key}")  # strict YAML

    def test_read_only_agents_cannot_edit(self):
        for name in ("scout", "architect", "debugger", "reviewer", "guide"):
            self.assertNotRegex(frontmatter(SETUP / "agents" / (name + ".md"))["tools"], "Edit|Write", name)

    def test_hooks_json_runs_on_any_python_name(self):
        hooks = json.loads((SETUP / "hooks" / "hooks.json").read_text(encoding="utf-8"))["hooks"]
        named = set()
        for groups in hooks.values():
            for group in groups:
                for handler in group["hooks"]:
                    self.assertEqual(handler["shell"], "bash")
                    files = re.findall(r'python3? "\$\{CLAUDE_PLUGIN_ROOT\}/hooks/(\w+\.py)"|py -3 "\$\{CLAUDE_PLUGIN_ROOT\}/hooks/(\w+\.py)"',
                                       handler["command"])
                    self.assertEqual(len(files), 3, handler["command"])
                    self.assertEqual(len({a or b for a, b in files}), 1)
                    named.add(files[0][0])
        self.assertTrue(all((SETUP / "hooks" / n).is_file() for n in named))
        self.assertEqual(named, {"workbench_dispatch.py", "workbench_read_guard.py", "workbench_fast_check.py",
                                 "workbench_nudge.py", "workbench_mcp_trim.py", "workbench_session.py"})  # the dispatcher imports the other hooks

    @unittest.skipIf(os.name == "nt", "needs a POSIX shell on PATH")
    def test_plugin_command_falls_back_when_python3_is_missing(self):
        folder = temp_dir(self)
        (folder / "python3").write_text("#!/bin/sh\nexit 49\n")  # the Windows Store stub behaves like this
        (folder / "python").write_text('#!/bin/sh\nexec "%s" "$@"\n' % sys.executable)
        for name in ("python3", "python"):
            (folder / name).chmod(0o755)
        hooks = json.loads((SETUP / "hooks" / "hooks.json").read_text(encoding="utf-8"))["hooks"]
        command = hooks["PreToolUse"][1]["hooks"][0]["command"]
        out = subprocess.run(["bash", "-c", command], input='{"tool_input": {"command": "rm -rf src"}}',
                             capture_output=True, text=True, encoding="utf-8", check=True,
                             env=dict(os.environ, PATH="%s:%s" % (folder, os.environ["PATH"]),
                                      CLAUDE_PLUGIN_ROOT=str(SETUP))).stdout
        self.assertEqual(json.loads(out)["hookSpecificOutput"]["permissionDecision"], "ask")

    def test_retired_files_are_removed_on_upgrade(self):
        folder = temp_dir(self)
        with mock.patch("sys.stdout", io.StringIO()):
            install.main(["--claude-dir", str(folder), "--apply", "--agents"])
            old, edited = folder / "agents" / "searcher.md", folder / "skills" / "team" / "SKILL.md"
            old.write_text("old")
            edited.parent.mkdir()
            edited.write_text("mine now")
            record = json.loads((folder / install.MANIFEST).read_text())
            record["files"].update({"agents/searcher.md": install.digest(old), "skills/team/SKILL.md": "0"})
            (folder / install.MANIFEST).write_text(json.dumps(record))
            install.main(["--claude-dir", str(folder), "--apply"])
        self.assertFalse(old.exists())
        self.assertTrue(edited.exists())


    def test_mode_undo_is_retired_from_a_modes_only_install(self):
        folder = temp_dir(self)
        with mock.patch("sys.stdout", io.StringIO()):
            install.main(["--claude-dir", str(folder), "--apply", "--modes"])
            old = folder / "skills" / "mode-undo"
            old.mkdir()
            record = json.loads((folder / install.MANIFEST).read_text())
            for name in ("SKILL.md", "mode_backup.py"):
                (old / name).write_text("old")
                record["files"]["skills/mode-undo/" + name] = install.digest(old / name)
            (folder / install.MANIFEST).write_text(json.dumps(record))
            install.main(["--claude-dir", str(folder), "--apply"])
        self.assertFalse(old.exists())
        self.assertTrue((folder / "skills" / "mode-default" / "mode_backup.py").is_file())
        self.assertFalse((folder / "agents").exists())  # retiring a mode file does not pull in the team


class OnePlugin(unittest.TestCase):
    def test_the_marketplace_lists_workbench_alone(self):
        market = json.loads((ROOT / ".claude-plugin" / "marketplace.json").read_text(encoding="utf-8"))
        self.assertEqual([(p["name"], p["source"]) for p in market["plugins"]], [("workbench", "./setup")])
        self.assertIs(market["forceRemoveDeletedPlugins"], True)

    def test_the_plugin_carries_the_buttons(self):
        modules = json.loads((SETUP / "hooks" / "hooks.json").read_text(encoding="utf-8"))["modules"]
        self.assertEqual(modules, ["./register.tsx"])

    def test_no_earlier_name_is_left(self):
        names = re.compile("|".join(("play" + "book", "mode" + "-?bar", "starter" + "-kit")), re.I)
        places = [ROOT / n for n in ("README.md", "README.ko.md", "CHANGELOG.md", "install.py")]
        for folder in (".claude-plugin", "docs", "setup", "templates", "tests", "tools"):
            places += [p for p in (ROOT / folder).rglob("*") if p.is_file()]
        for path in places:
            name = path.relative_to(ROOT).as_posix()
            if name.startswith("setup/library/vendor/") or name == "setup/library/checksums.json" or "__pycache__" in name:
                continue  # other projects' texts stay word for word
            self.assertIsNone(names.search(name), name)
            if path.suffix in (".py", ".md", ".json", ".tsx", ".ts", ".html", ".csv", ".txt"):
                self.assertIsNone(names.search(path.read_text(encoding="utf-8")), name)


class Trim(unittest.TestCase):
    def test_which_commands_are_wrapped(self):
        for command in ("dotnet test", "cargo test --all", "npx vitest run", "jest src", "python3 -m unittest discover -s tests",
                        "pytest -q", "go test ./...", "pnpm test", "./gradlew test", "cargo build", "npm run build"):
            self.assertRegex(command, trim.PATTERN)
            self.assertIsNotNone(trim.PATTERN.fullmatch(command), command)
        for command in ("vitest --watch", "cargo test | head", "jest && rm x", "cargo publish", "echo pytest"):
            out = run_hook("workbench_trim_tests.py", {"tool_input": {"command": command}})
            self.assertEqual(out, "", command)

    def filtered(self, lines):
        out = io.BytesIO()
        trim.filter_output(io.BytesIO("".join(l + "\n" for l in lines).encode()), out)
        return out.getvalue().decode()

    def test_short_output_is_untouched(self):
        self.assertEqual(self.filtered(["a", "b"]), "a\nb\n")

    def test_long_output_keeps_failures_tail_and_full_log(self):
        text = self.filtered(["ok %d" % i for i in range(50)] + ["FAILED test_x - AssertionError"]
                             + ["ok %d" % i for i in range(300)])
        self.assertIn("FAILED test_x", text)
        self.assertLess(len(text.splitlines()), 100)
        path = Path(re.search(r"full output: (.*)\]", text).group(1))
        self.addCleanup(path.unlink)
        self.assertEqual(len(path.read_bytes().splitlines()), 351)

    @unittest.skipIf(os.name == "nt", "needs a POSIX shell on PATH")
    def test_wrapper_keeps_the_exit_code(self):
        result = subprocess.run(["bash", "-c", trim.wrap('sh -c "echo boom; exit 3"')], capture_output=True)
        self.assertEqual((result.returncode, result.stdout), (3, b"boom\n"))


class Guards(unittest.TestCase):
    def test_vague_requests(self):
        for prompt in ("이거 다 고쳐줘", "리팩토링해줘", "코드 좀 정리해", "fix everything", "refactor the codebase",
                       "clean up this", "make it better", "전부 알아서 수정해"):
            self.assertTrue(workbench_scope.vague(prompt), prompt)
        for prompt in ("src/app.py 리팩토링해줘", "fix the typo in the README title", "이 함수가 뭐 하는지 설명해줘",
                       "/orchestrate refactor everything", "add a --by option to report", "x" * 300 + " fix everything"):
            self.assertFalse(workbench_scope.vague(prompt), prompt)
        out = run_hook("workbench_scope.py", {"prompt": "다 고쳐줘"})
        self.assertIn("proceed", json.loads(out)["hookSpecificOutput"]["additionalContext"])

    def test_grep_content_is_capped_and_explicit_limit_respected(self):
        out = run_hook("workbench_read_guard.py", {"tool_name": "Grep", "tool_input": {"pattern": "x", "output_mode": "content"}})
        updated = json.loads(out)["hookSpecificOutput"]["updatedInput"]
        self.assertEqual((updated["pattern"], updated["head_limit"]), ("x", 100))
        for tool_input in ({"pattern": "x"}, {"pattern": "x", "output_mode": "content", "head_limit": 0}):
            self.assertEqual(run_hook("workbench_read_guard.py", {"tool_name": "Grep", "tool_input": tool_input}), "")

    def test_logs_have_a_lower_read_limit(self):
        folder = temp_dir(self)
        for name, blocked in (("a.log", True), ("a.py", False)):
            (folder / name).write_text("line\n" * 2500)
            self.assertEqual(bool(workbench_read_guard.reason({"file_path": str(folder / name)})), blocked, name)

    def test_same_command_failing_twice(self):
        def call(i, command):
            return [{"type": "assistant", "message": {"content": [{"type": "tool_use", "id": i, "name": "Bash",
                                                                    "input": {"command": command}}]}},
                    {"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": i, "is_error": True}]}}]
        self.assertTrue(workbench_nudge.repeated(call("1", "make"), "make"))
        self.assertFalse(workbench_nudge.repeated(call("1", "ls x"), "make"))

    def test_context_message_follows_the_prompt_language(self):
        self.assertIn("토큰", workbench_context.user_message(120000, "계속해"))
        self.assertIn("/handoff", workbench_context.user_message(120000, "go on"))

    def test_session_rules_stay_silent_when_the_installer_added_them(self):
        folder = temp_dir(self)
        env = {"CLAUDE_CONFIG_DIR": str(folder), "WORKBENCH_COACH": "0"}
        text = run_hook("workbench_session.py", {}, env)
        self.assertIn("L3", text)
        self.assertNotIn("Coach mode", text)
        self.assertIn("Coach mode", run_hook("workbench_session.py", {}, dict(env, WORKBENCH_COACH="1")))
        (folder / "CLAUDE.md").write_text("<!-- workbench:begin -->\n")
        self.assertEqual(run_hook("workbench_session.py", {}, env), "")


class Scan(unittest.TestCase):
    def test_reports_stack_and_secret_risks_without_reading_secrets(self):
        folder, home = temp_dir(self), temp_dir(self)
        (folder / "package.json").write_text("{}")
        (folder / ".env").write_text("TOKEN=do-not-print")
        text = scan.scan(folder, home)
        for expected in ("JavaScript", "CLAUDE.md: MISSING", "not a git", "no deny rule", ".gitignore"):
            self.assertIn(expected, text)
        self.assertNotIn("do-not-print", text)
        (folder / ".claude").mkdir()
        (folder / ".claude" / "settings.json").write_text(json.dumps({"permissions": {"deny": ["Read(.env)"]}}))
        self.assertNotIn("no deny rule", scan.scan(folder, home))


class ProtectEnv(unittest.TestCase):
    def run_scan(self, *args, cwd=None):
        return subprocess.run([sys.executable, str(SETUP / "skills" / "start" / "scan.py"), "--protect-env", *args],
                              capture_output=True, cwd=cwd, env=dict(os.environ, PYTHONUTF8="1"))

    def project(self):
        d = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, str(d), True)
        return d

    def test_create_then_idempotent(self):
        d = self.project()
        r = self.run_scan(str(d))
        self.assertEqual(r.returncode, 0)
        path = d / ".claude" / "settings.local.json"
        self.assertEqual(json.loads(r.stdout), {"added": True, "path": str(path)})
        self.assertEqual(json.loads(path.read_text())["permissions"]["deny"], ["Read(**/.env)"])
        r = self.run_scan(str(d))
        self.assertFalse(json.loads(r.stdout)["added"])
        self.assertEqual(json.loads(path.read_text())["permissions"]["deny"], ["Read(**/.env)"])
        self.assertEqual([p.name for p in (d / ".claude").iterdir()], ["settings.local.json"])

    def test_preserves_other_keys(self):
        d = self.project()
        (d / ".claude").mkdir()
        orig = {"model": "x", "permissions": {"allow": ["Bash(ls)"], "deny": ["Bash(rm *)"], "defaultMode": "plan"}, "z": [1]}
        path = d / ".claude" / "settings.local.json"
        path.write_text(json.dumps(orig))
        self.assertTrue(json.loads(self.run_scan(str(d)).stdout)["added"])
        got = json.loads(path.read_text())
        orig["permissions"]["deny"].append("Read(**/.env)")
        self.assertEqual(got, orig)
        self.assertEqual(list(got), list(orig))
        self.assertEqual(list(got["permissions"]), ["allow", "deny", "defaultMode"])

    def test_bom_accepted(self):
        d = self.project()
        (d / ".claude").mkdir()
        path = d / ".claude" / "settings.local.json"
        path.write_bytes(b"\xef\xbb\xbf" + b'{"model": "x"}')
        r = self.run_scan(str(d))
        self.assertEqual(r.returncode, 0, r.stderr)
        got = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(got["model"], "x")
        self.assertEqual(got["permissions"]["deny"], ["Read(**/.env)"])

    @unittest.skipUnless(os.name == "posix", "POSIX modes")
    def test_mode_preserved(self):
        d = self.project()
        (d / ".claude").mkdir()
        path = d / ".claude" / "settings.local.json"
        path.write_text("{}")
        os.chmod(path, 0o644)
        self.assertEqual(self.run_scan(str(d)).returncode, 0)
        self.assertEqual(os.stat(path).st_mode & 0o777, 0o644)

    def test_changed_between_read_and_replace_refused(self):
        d = self.project()
        (d / ".claude").mkdir()
        path = d / ".claude" / "settings.local.json"
        path.write_text('{"a": 1}')
        real = scan.tempfile.mkstemp

        def racing(*a, **k):
            path.write_text('{"a": 2, "b": 3}')
            return real(*a, **k)

        with mock.patch.object(scan.tempfile, "mkstemp", racing):
            with self.assertRaises(ValueError):
                scan.protect_env(str(d))
        self.assertEqual(path.read_text(), '{"a": 2, "b": 3}')
        self.assertEqual([p.name for p in (d / ".claude").iterdir()], ["settings.local.json"])

    def test_refusals_leave_file(self):
        for body in (b"{broken", b"[1]", b'{"permissions": []}', b'{"permissions": {"deny": "x"}}'):
            d = self.project()
            (d / ".claude").mkdir()
            path = d / ".claude" / "settings.local.json"
            path.write_bytes(body)
            r = self.run_scan(str(d))
            self.assertNotEqual(r.returncode, 0, body)
            self.assertTrue(r.stderr)
            self.assertEqual(path.read_bytes(), body)

    @unittest.skipUnless(hasattr(os, "symlink"), "no symlinks")
    def test_symlink_refusals(self):
        d = self.project()
        real = self.project()
        try:
            os.symlink(str(real), str(d / ".claude"))
        except (OSError, NotImplementedError):
            self.skipTest("symlink not permitted")
        self.assertNotEqual(self.run_scan(str(d)).returncode, 0)
        self.assertEqual(list(real.iterdir()), [])
        d2 = self.project()
        (d2 / ".claude").mkdir()
        target = real / "t.json"
        target.write_text("{}")
        os.symlink(str(target), str(d2 / ".claude" / "settings.local.json"))
        self.assertNotEqual(self.run_scan(str(d2)).returncode, 0)
        self.assertEqual(target.read_text(), "{}")

    def test_default_cwd(self):
        d = self.project()
        r = self.run_scan(cwd=str(d))
        self.assertEqual(r.returncode, 0)
        self.assertTrue((d / ".claude" / "settings.local.json").exists())


if __name__ == "__main__":
    unittest.main()
