"""workbench_dispatch.py: one process per event, merged output, isolated hooks; install and doctor wiring."""
import contextlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "setup" / "hooks"))
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT))
import doctor  # noqa: E402
import install  # noqa: E402
import workbench_dispatch as dispatch  # noqa: E402

DISPATCHER = ROOT / "setup" / "hooks" / "workbench_dispatch.py"


def fake(name, main):
    module = types.ModuleType(name)
    module.main = main
    return module


def say(obj):
    def main(*_):
        print(json.dumps(obj))
        return 0
    return main


def ctx(text, message=None):
    obj = {"hookSpecificOutput": {"hookEventName": "UserPromptSubmit", "additionalContext": text}}
    if message:
        obj["systemMessage"] = message
    return obj


def decide(kind):
    return {"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": kind,
                                   "permissionDecisionReason": kind}}


class Fakes(unittest.TestCase):
    def use(self, event, **mains):
        """Replace the hooks of an event with fake modules; mains maps a module name to its main()."""
        names = [(n, "fake_" + n) for n in mains]
        patch = mock.patch.dict(dispatch.GROUPS, {event: names})
        patch.start()
        self.addCleanup(patch.stop)
        modules = {"fake_" + n: fake("fake_" + n, m) for n, m in mains.items()}
        patch = mock.patch.dict(sys.modules, modules)
        patch.start()
        self.addCleanup(patch.stop)

    def call(self, event, data=None):
        return dispatch.dispatch(event, json.dumps(data or {}).encode())

    def test_user_prompt_merges_context_and_messages(self):
        self.use("user-prompt", a=say(ctx("one", "m1")), b=lambda *_: 0, c=say(ctx("three", "m3")))
        out = json.loads(self.call("user-prompt"))
        self.assertEqual(out["hookSpecificOutput"]["additionalContext"], "one\nthree")
        self.assertEqual(out["hookSpecificOutput"]["hookEventName"], "UserPromptSubmit")
        self.assertEqual(out["systemMessage"], "m1\nm3")

    def test_every_hook_gets_the_same_stdin(self):
        seen = []

        def reader(*_):
            seen.append(sys.stdin.buffer.read())
            return 0
        self.use("user-prompt", a=reader, b=reader)
        self.call("user-prompt", {"prompt": "hi"})
        self.assertEqual(seen, [b'{"prompt": "hi"}'] * 2)

    def test_pre_group_stops_at_ask_or_deny(self):
        ran = []

        def second(*_):
            ran.append(1)
            print(json.dumps(decide("deny")))
            return 0
        for kind in ("ask", "deny"):
            ran.clear()
            self.use("pre-bash", a=say(decide(kind)), b=second)
            out = json.loads(self.call("pre-bash"))
            self.assertEqual(out["hookSpecificOutput"]["permissionDecision"], kind)
            self.assertEqual(ran, [])

    def test_pre_group_continues_after_a_quiet_first_hook(self):
        update = {"hookSpecificOutput": {"hookEventName": "PreToolUse", "updatedInput": {"command": "x"}}}
        self.use("pre-bash", a=lambda *_: 0, b=say(update))
        self.assertEqual(json.loads(self.call("pre-bash")), update)
        self.use("pre-edit", a=say(update), b=say(decide("deny")))
        out = json.loads(self.call("pre-edit"))["hookSpecificOutput"]
        self.assertEqual((out["permissionDecision"], out["updatedInput"]), ("deny", {"command": "x"}))

    def test_a_failing_or_garbage_hook_does_not_silence_the_others(self):
        def boom(*_):
            print("half")
            raise RuntimeError("x")

        def exits(*_):
            raise SystemExit(3)

        def garbage(*_):
            print("not json {")
            return 0
        self.use("user-prompt", a=boom, b=garbage, c=exits, d=say(ctx("alive")))
        err = io.StringIO()
        before = sys.stdin, sys.stdout
        with contextlib.redirect_stderr(err):
            out = json.loads(self.call("user-prompt"))
        self.assertEqual(out["hookSpecificOutput"]["additionalContext"], "alive")
        self.assertEqual((sys.stdin, sys.stdout), before)
        self.assertEqual(err.getvalue(), "")

    def test_all_hooks_failing_prints_nothing(self):
        def boom(*_):
            raise ValueError
        self.use("pre-edit", a=boom, b=boom)
        self.assertEqual(self.call("pre-edit"), "")

    def test_env_is_restored(self):
        def changes(*_):
            os.environ["WORKBENCH_TEST_LEAK"] = "1"
            return 0
        self.use("pre-edit", a=changes)
        self.call("pre-edit")
        self.assertNotIn("WORKBENCH_TEST_LEAK", os.environ)

    def test_session_start_runs_compact_only_after_a_compaction(self):
        def text(value):
            def main(*_):
                sys.stdout.buffer.write((value + "\n").encode())
                return 0
            return main
        self.use("session-start", session=text("rules"), compact=text("pitfalls"))
        for source, expected in (("startup", "rules\n"), ("clear", "rules\n"), ("compact", "rules\npitfalls\n")):
            self.assertEqual(self.call("session-start", {"source": source}), expected, source)
        self.assertEqual(self.call("session-start"), "rules\n")

    def test_unknown_event_and_unreadable_input_are_silent(self):
        self.assertEqual(self.call("nope"), "")
        self.assertEqual(dispatch.dispatch("pre-bash", b"\xff not json"), "")


class RealHooks(unittest.TestCase):
    def run_event(self, event, data, disabled=None):
        env = {k: v for k, v in os.environ.items() if k not in ("WORKBENCH_DISABLED_HOOKS", "CLAUDE_PROJECT_DIR")}
        if disabled:
            env["WORKBENCH_DISABLED_HOOKS"] = disabled
        done = subprocess.run([sys.executable, str(DISPATCHER), event], input=json.dumps(data).encode(),
                              capture_output=True, env=env)
        self.assertEqual(done.returncode, 0)
        self.assertEqual(done.stderr, b"")
        return json.loads(done.stdout) if done.stdout.strip() else None

    def test_guard_decision_and_per_hook_disable(self):
        data = {"tool_name": "Bash", "tool_input": {"command": "git push --force"}}
        self.assertEqual(self.run_event("pre-bash", data)["hookSpecificOutput"]["permissionDecision"], "ask")
        self.assertIsNone(self.run_event("pre-bash", data, "guard"))
        self.assertIsNone(self.run_event("pre-bash", data, "all"))
        self.assertIsNone(self.run_event("pre-bash", data, "trim,guard"))

    def test_trim_runs_when_guard_is_quiet_and_can_be_disabled_alone(self):
        data = {"tool_name": "Bash", "tool_input": {"command": "pytest -q"}}
        out = self.run_event("pre-bash", data)["hookSpecificOutput"]
        self.assertIn("updatedInput", out)
        self.assertIsNone(self.run_event("pre-bash", data, "trim"))
        risky = {"tool_name": "Bash", "tool_input": {"command": "git push --force"}}
        self.assertEqual(self.run_event("pre-bash", risky, "trim")["hookSpecificOutput"]["permissionDecision"], "ask")

    def test_edit_guard_deny_and_disable(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        data = {"tool_name": "Edit", "cwd": folder.name, "tool_input": {"file_path": str(Path(folder.name) / "a.py")}}
        env = dict(os.environ, WORKBENCH_READONLY="1", CLAUDE_PROJECT_DIR=folder.name)
        env.pop("WORKBENCH_DISABLED_HOOKS", None)
        done = subprocess.run([sys.executable, str(DISPATCHER), "pre-edit"], input=json.dumps(data).encode(),
                              capture_output=True, env=env)
        self.assertEqual(json.loads(done.stdout)["hookSpecificOutput"]["permissionDecision"], "deny")
        env["WORKBENCH_DISABLED_HOOKS"] = "editguard"
        done = subprocess.run([sys.executable, str(DISPATCHER), "pre-edit"], input=json.dumps(data).encode(),
                              capture_output=True, env=env)
        self.assertNotIn(b"edit guard", done.stdout)

    def test_session_start_prints_rules_for_startup_only_once(self):
        done = subprocess.run([sys.executable, str(DISPATCHER), "session-start"], input=b'{"source":"startup"}',
                              capture_output=True, env=dict(os.environ, WORKBENCH_FORCE_RULES="1"))
        self.assertEqual(done.returncode, 0)
        self.assertTrue(done.stdout)
        self.assertEqual(done.stderr, b"")


def run(folder, *args):
    with contextlib.redirect_stdout(io.StringIO()):
        return install.main([*args, "--claude-dir", str(folder)])


def handlers(settings):
    return [h for groups in settings.get("hooks", {}).values() for g in groups for h in g["hooks"]]


class Wiring(unittest.TestCase):
    def setUp(self):
        temp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, temp, True)
        self.dir = Path(temp).resolve() / "claude"
        self.dir.mkdir()
        (self.dir / "settings.json").write_text('{"theme": "dark"}\n', encoding="utf-8")

    def settings(self):
        return json.loads((self.dir / "settings.json").read_text(encoding="utf-8"))

    def events(self, windows):
        found = {}
        for event, _, handler in install.commands(self.dir) if windows == install.WINDOWS else []:
            found.setdefault(event, []).append(handler)
        return found

    def test_four_events_call_the_dispatcher_in_both_command_forms(self):
        with mock.patch.object(install, "WINDOWS", True):
            win = install.commands(self.dir)
        with mock.patch.object(install, "WINDOWS", False):
            posix = install.commands(self.dir)
        args = [h["args"][1] for _, _, h in win if h["args"][0].endswith("workbench_dispatch.py")]
        self.assertEqual(sorted(args), ["post-bash", "pre-bash", "pre-edit", "session-start", "stop", "user-prompt"])
        lines = [h["command"] for _, _, h in posix if "workbench_dispatch.py" in h["command"]]
        self.assertEqual(sorted(c.rsplit(" ", 1)[1] for c in lines), sorted(args))
        self.assertTrue(all(c.startswith('python3 "') and c.split('"')[1].endswith("/hooks/workbench_dispatch.py")
                            for c in lines))
        for commands in (win, posix):  # nothing else registers a hook the dispatcher already runs
            text = json.dumps(commands)
            for name in sum(install.DISPATCH.values(), []):
                self.assertNotIn(name, text)
        self.assertEqual(len(win), 10)
        self.assertEqual(len(posix), 10)

    def test_dispatcher_and_its_hooks_are_installed(self):
        run(self.dir, "--apply")
        for name in ["workbench_dispatch.py"] + sum(install.DISPATCH.values(), []):
            self.assertTrue((self.dir / "hooks" / name).is_file(), name)
        self.assertEqual(run(self.dir, "--check"), 0)

    def legacy_install(self, windows):
        """settings.json as an older version wrote it: one entry per hook."""
        with mock.patch.object(install, "WINDOWS", windows):
            run(self.dir, "--apply")
            settings, record = self.settings(), json.loads((self.dir / install.MANIFEST).read_text(encoding="utf-8"))
            dispatcher = [h for h in handlers(settings) if "workbench_dispatch.py" in json.dumps(h)]
            for event in list(settings["hooks"]):
                for group in settings["hooks"][event]:
                    group["hooks"] = [h for h in group["hooks"] if h not in dispatcher]
                settings["hooks"][event] = [g for g in settings["hooks"][event] if g["hooks"]]
            old = install.legacy_handlers(self.dir)
            settings["hooks"].setdefault("PreToolUse", []).extend({"matcher": "Bash", "hooks": [h]} for h in old[:4])
            settings["hooks"].setdefault("UserPromptSubmit", []).extend({"hooks": [h]} for h in old[4:7])
            settings["hooks"].setdefault("SessionStart", []).extend({"matcher": "compact", "hooks": [h]} for h in old[7:])
            record["hooks"] = [h for h in record["hooks"] if h not in dispatcher] + old
            (self.dir / "settings.json").write_text(json.dumps(settings), encoding="utf-8")
            (self.dir / install.MANIFEST).write_text(json.dumps(record), encoding="utf-8")
            return old

    def test_apply_replaces_legacy_entries_and_uninstall_removes_everything(self):
        for windows in (True, False):
            with self.subTest(windows=windows):
                old = self.legacy_install(windows)
                with mock.patch.object(install, "WINDOWS", windows):
                    run(self.dir, "--apply")
                    after = handlers(self.settings())
                    self.assertFalse([h for h in after if h in old])
                    self.assertEqual(sum("workbench_dispatch.py" in json.dumps(h) for h in after), 6)
                    for groups in self.settings()["hooks"].values():
                        self.assertTrue(all(g["hooks"] for g in groups))
                    again = self.settings()
                    run(self.dir, "--apply")
                    self.assertEqual(self.settings(), again)
                    run(self.dir, "--uninstall")
                self.assertEqual(self.settings(), {"theme": "dark"})

    def test_doctor_flags_only_real_duplicates(self):
        run(self.dir, "--apply")
        project = self.dir.parent / "project"
        project.mkdir()

        def report():
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                doctor.main(["--claude-dir", str(self.dir), "--project", str(project), "--json"])
            return json.loads(out.getvalue())

        def messages(level):
            return " | ".join(i["message"] for i in report() if i["level"] == level)
        self.assertNotIn("runs twice", messages("WARN"))
        self.assertNotIn("missing", messages("FAIL") + messages("WARN"))
        self.assertEqual(messages("FAIL"), "")
        settings = self.settings()
        settings["hooks"].setdefault("UserPromptSubmit", []).append(
            {"hooks": [install.handler_for(self.dir, "workbench_scope.py")]})
        (self.dir / "settings.json").write_text(json.dumps(settings), encoding="utf-8")
        self.assertIn("workbench_scope.py is registered on its own and by workbench_dispatch.py", messages("WARN"))

    def test_legacy_only_install_does_not_warn_about_duplicates(self):
        self.legacy_install(install.WINDOWS)
        project = self.dir.parent / "project"
        project.mkdir()
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            doctor.main(["--claude-dir", str(self.dir), "--project", str(project), "--json"])
        self.assertNotIn("runs twice", out.getvalue())

    def test_doctor_traces_dispatcher_imports(self):
        used = doctor.needed(["workbench_dispatch.py"])
        for name in sum(install.DISPATCH.values(), []):
            self.assertIn(name, used)


class ExitAndOutput(Fakes):
    def test_parse_takes_the_last_json_line(self):
        self.assertEqual(dispatch.parse('noise\n{"a": 1}\n{"b": 2}\n'), {"b": 2})
        self.assertIsNone(dispatch.parse("just text"))

    def test_pre_hook_exit_2_is_a_deny(self):
        def blocker(*_):
            sys.stderr.write("blocked by policy")
            raise SystemExit(2)
        reached = []
        self.use("pre-edit", a=blocker, b=lambda *_: reached.append(1))
        out = json.loads(self.call("pre-edit"))
        self.assertEqual(out["hookSpecificOutput"]["permissionDecision"], "deny")
        self.assertIn("blocked by policy", out["hookSpecificOutput"]["permissionDecisionReason"])
        self.assertEqual(reached, [])

    def test_exit_0_and_non_pre_exit_stay_quiet(self):
        def quiet(*_):
            raise SystemExit(0)

        def bad(*_):
            raise SystemExit(2)
        self.use("pre-edit", a=quiet)
        self.assertEqual(self.call("pre-edit"), "")
        self.use("user-prompt", a=bad)
        self.assertEqual(self.call("user-prompt"), "")


if __name__ == "__main__":
    unittest.main()
