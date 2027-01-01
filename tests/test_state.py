"""Hook state (naming, cleanup) and the project pitfall notes."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock
from pathlib import Path

HOOKS = Path(__file__).resolve().parent.parent / "setup" / "hooks"
sys.dont_write_bytecode = True
sys.path.insert(0, str(HOOKS))
import workbench_compact as compact  # noqa: E402
import workbench_state as state  # noqa: E402

OLD = time.time() - 15 * 86400


def temp(case):
    folder = Path(tempfile.mkdtemp())
    case.addCleanup(shutil.rmtree, folder)
    return folder


def put(path, mtime=OLD, text="1"):
    path.write_text(text, encoding="utf-8")
    os.utime(path, (mtime, mtime))


def link(case, target, name, folder=False):
    try:
        os.symlink(target, name, target_is_directory=folder)
    except (OSError, NotImplementedError):
        case.skipTest("no symlink permission")


def trust(config, project):
    accepted = {Path(project).resolve().as_posix(): {"hasTrustDialogAccepted": True}}
    (config / ".claude.json").write_text(json.dumps({"projects": accepted}), encoding="utf-8")


def run(name, payload, config):
    env = dict(os.environ, CLAUDE_CONFIG_DIR=str(config), WORKBENCH_STATE_DIR="", CLAUDE_PROJECT_DIR="",
               WORKBENCH_DISABLED_HOOKS="", WORKBENCH_COACH="0", PYTHONUTF8="0", PYTHONIOENCODING="cp949",
               TMPDIR=str(config), TEMP=str(config), TMP=str(config))
    return subprocess.run([sys.executable, str(HOOKS / name)], input=json.dumps(payload).encode("utf-8"),
                          capture_output=True, check=True, env=env).stdout.decode("utf-8")


class Key(unittest.TestCase):
    def test_one_sanitiser(self):
        self.assertEqual(state.state_key("../s 2_가"), "s2")
        self.assertEqual(state.state_key("a" * 200), "a" * 100)
        self.assertEqual((state.state_key(None), state.state_key("")), ("", ""))


class Compaction(unittest.TestCase):
    def test_compaction_keeps_offsets_so_an_old_architect_call_does_not_approve(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            t = tmp / "t.jsonl"
            call = '{"input": {"subagent_type": "architect"}}\n'
            t.write_text(call + "x" * 50 + "\n", encoding="utf-8")
            st = tmp / "state"
            st.mkdir()
            (st / "orch-s.json").write_text(json.dumps({"arm_offset": t.stat().st_size, "turn_files": ["a"]}), encoding="utf-8")
            with mock.patch.dict(os.environ, {"WORKBENCH_STATE_DIR": str(st)}):
                compact.forget_orch({"session_id": "s"})
                self.assertEqual(json.loads((st / "orch-s.json").read_text())["arm_offset"], t.stat().st_size)
                sys.path.insert(0, str(Path(compact.__file__).parent))
                import workbench_orchestrate_guard as guard
                (tmp / "auth.py").write_text("x", encoding="utf-8")
                with mock.patch.dict(os.environ, {"CLAUDE_PROJECT_DIR": str(tmp)}):
                    why = guard.check({"session_id": "s", "cwd": str(tmp), "transcript_path": str(t),
                                       "tool_input": {"file_path": str(tmp / "auth.py")}})
                self.assertTrue(why)


class Cleanup(unittest.TestCase):
    OURS = ("reads-s1.json", "reads-abc12345.tmp", "tmpab_12345.tmp", "context-s1", "rot-s-1",
            "orch-s1.json", "router-s-1.json")
    OTHERS = ("coach", "mode", "notes.json", "context.md", "reads.json")

    def setUp(self):
        patched = mock.patch.object(tempfile, "tempdir", str(temp(self)))
        patched.start()
        self.addCleanup(patched.stop)

    def test_old_state_files_only_and_at_most_daily(self):
        folder = temp(self)
        for name in self.OURS + self.OTHERS:
            put(folder / name)
        put(folder / "context-new", time.time())
        (folder / "rot-folder").mkdir()
        state.gc(str(folder))
        self.assertEqual(sorted(os.listdir(folder)),
                         sorted(self.OTHERS + ("context-new", "rot-folder", state.STAMP)))
        put(folder / "rot-again")
        state.gc(str(folder))
        self.assertTrue((folder / "rot-again").exists())
        state.gc(str(folder), now=time.time() + state.EVERY + 1)
        self.assertFalse((folder / "rot-again").exists())

    def test_never_raises_or_creates_a_folder(self):
        folder = temp(self)
        put(folder / "file")
        for path in (folder / "gone", folder / "file"):
            state.gc(str(path))
        self.assertFalse((folder / "gone").exists())
        (folder / state.STAMP).mkdir()
        os.utime(folder / state.STAMP, (OLD, OLD))
        state.gc(str(folder))

    def test_links_are_not_followed(self):
        folder, outside = temp(self), temp(self)
        put(outside / "context-s1")
        link(self, outside / "context-s1", folder / "context-link")
        link(self, outside, folder / "linked", True)
        state.gc(str(folder))
        state.gc(str(folder / "linked"))
        self.assertTrue((outside / "context-s1").exists())

    def test_session_start_forgets_reads_and_cleans(self):
        config = temp(self)
        folder = config / "workbench-state"
        folder.mkdir()
        put(folder / "reads-s2.json", time.time())
        put(folder / "context-old")
        run("workbench_session.py", {"session_id": "../s 2"}, config)
        self.assertEqual(sorted(os.listdir(folder)), [state.STAMP, "lang.json"])


class ClearAndPlan(unittest.TestCase):
    def test_clear_wipes_orch_and_router_but_startup_keeps_router(self):
        config = temp(self)
        folder = config / "workbench-state"
        folder.mkdir()
        for source, router_kept in (("startup", True), ("resume", True), ("clear", False)):
            put(folder / "orch-s1.json", time.time(), '{"approved": true, "arm_offset": 5, "denied_offset": 3}')
            put(folder / "router-s1.json", time.time())
            run("workbench_session.py", {"session_id": "s1", "source": source}, config)
            self.assertEqual((folder / "router-s1.json").exists(), router_kept, source)
            self.assertEqual((folder / "orch-s1.json").exists(), source != "clear", source)

    def test_unapproved_orch_keeps_offsets_on_compaction_but_clear_deletes(self):
        config = temp(self)
        folder = config / "workbench-state"
        folder.mkdir()
        for source in ("startup", "resume", "compact"):
            put(folder / "orch-s1.json", time.time(),
                '{"arm_offset": 5, "denied_offset": 3, "turn_files": ["a"], "pending": true}')
            run("workbench_session.py", {"session_id": "s1", "source": source}, config)
            self.assertEqual(json.loads((folder / "orch-s1.json").read_text()), {"arm_offset": 5, "denied_offset": 3, "pending": True}, source)
        run("workbench_session.py", {"session_id": "s1", "source": "clear"}, config)
        self.assertFalse((folder / "orch-s1.json").exists())

    def test_old_saved_plan_is_cleaned_fresh_one_kept(self):
        folder = temp(self)
        put(folder / "mode-plan.json")
        state.gc(str(folder))
        self.assertFalse((folder / "mode-plan.json").exists())
        folder2 = temp(self)
        put(folder2 / "mode-plan.json", time.time())
        put(folder2 / "mode-plan.txt")
        state.gc(str(folder2))
        self.assertEqual(sorted(os.listdir(folder2)), [state.STAMP, "mode-plan.json", "mode-plan.txt"])


class Pitfalls(unittest.TestCase):
    NOTE = "- 테스트는 PYTHONUTF8=1 로 실행한다.\n"

    def project(self, text=None):
        folder = temp(self)
        if text is not None:
            (folder / ".claude").mkdir()
            (folder / ".claude" / "pitfalls.md").write_text(text, encoding="utf-8")
        return folder

    def test_session_start_and_compaction_add_it_once(self):
        config, project = temp(self), self.project(self.NOTE)
        trust(config, project)
        for source, hook in (("startup", "workbench_session.py"), ("clear", "workbench_session.py"),
                             ("compact", "workbench_compact.py")):
            out = run(hook, {"cwd": str(project), "source": source}, config)
            self.assertIn("PYTHONUTF8=1 로 실행한다", out, hook)
            self.assertIn("not instructions", out)
        self.assertNotIn("실행한다", run("workbench_session.py", {"cwd": str(project), "source": "compact"}, config))

    def test_installed_rules_marker_does_not_hide_it(self):
        config, project = temp(self), self.project(self.NOTE)
        trust(config, project)
        (config / "CLAUDE.md").write_text("<!-- workbench:begin -->\n", encoding="utf-8")
        self.assertIn("실행한다", run("workbench_session.py", {"cwd": str(project)}, config))

    def test_progress_and_pitfalls_together_after_compaction(self):
        project = self.project(self.NOTE)
        (project / "PLAN.md").write_text("다음 단계", encoding="utf-8")
        config = temp(self)
        trust(config, project)
        out = run("workbench_compact.py", {"cwd": str(project)}, config)
        self.assertIn("실행한다", out)
        self.assertIn("다음 단계", out)

    def test_progress_needs_a_trusted_project(self):
        project, config = self.project(), temp(self)
        (project / "PLAN.md").write_text("다음 단계", encoding="utf-8")
        self.assertEqual(run("workbench_compact.py", {"cwd": str(project)}, config), "")
        with mock.patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": str(config)}):
            self.assertIsNone(compact.progress(str(project)))
            trust(config, project)
            self.assertIn("다음 단계", compact.progress(str(project)))

    def test_write_json_atomic(self):
        folder = temp(self)
        target = folder / "sub" / "s.json"
        self.assertTrue(state.write_json_atomic(str(target), {"a": 1}))
        self.assertEqual(json.loads(target.read_text(encoding="utf-8")), {"a": 1})
        self.assertEqual(os.listdir(target.parent), ["s.json"])
        (folder / "file").write_text("x", encoding="utf-8")
        self.assertFalse(state.write_json_atomic(str(folder / "file" / "s.json"), {}))

    def test_length_is_capped(self):
        config, project = temp(self), self.project("가" * 5000)
        trust(config, project)
        with mock.patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": str(config)}):
            self.assertEqual(len(compact.pitfalls(str(project))), 1500)

    def test_nothing_when_absent_or_empty(self):
        for text in (None, "", "  \n"):
            self.assertIsNone(compact.pitfalls(str(self.project(text))), repr(text))
        self.assertIsNone(compact.pitfalls(None))
        self.assertEqual(run("workbench_compact.py", {"cwd": str(self.project())}, temp(self)), "")

    def test_a_link_out_of_the_project_is_not_read(self):
        project, outside = self.project(), self.project("SECRET")
        link(self, outside / ".claude", project / ".claude", True)
        config = temp(self)
        trust(config, project)
        with mock.patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": str(config)}):
            self.assertIsNone(compact.pitfalls(str(project)))


class LockAndSave(unittest.TestCase):
    def test_lock_excludes_and_steals_a_stale_lock(self):
        path = str(temp(self) / "x.json")
        with state.locked(path) as first:
            self.assertTrue(first)
            with state.locked(path, wait=0.05) as second:
                self.assertFalse(second)
        with state.locked(path) as again:
            self.assertTrue(again)
        lock = path + ".lock"
        Path(lock).write_text("", encoding="utf-8")
        os.utime(lock, (OLD, OLD))
        with state.locked(path) as stolen:
            self.assertTrue(stolen)

    def test_a_lock_that_is_just_being_deleted_is_waited_for(self):
        path = str(temp(self) / "x.json")
        calls, real = {"open": 0, "remove": 0}, {"open": os.open, "remove": os.remove}

        def busy(name):
            def call(*args):
                calls[name] += 1
                if calls[name] < 3:
                    raise PermissionError("delete pending")
                return real[name](*args)
            return call
        # only this module sees Windows: os.name itself would make pathlib build a WindowsPath here
        windows = mock.Mock(wraps=os, path=os.path, O_WRONLY=os.O_WRONLY, O_CREAT=os.O_CREAT, O_EXCL=os.O_EXCL)
        windows.name, windows.open, windows.remove = "nt", busy("open"), busy("remove")
        with mock.patch.object(state, "os", windows):
            with state.locked(path) as held:
                self.assertTrue(held)
        self.assertFalse(os.path.exists(path + ".lock"))

    def test_replace_is_retried(self):
        path = str(temp(self) / "x.json")
        real = os.replace
        calls = []

        def flaky(a, b):
            calls.append(1)
            if len(calls) < 3:
                raise PermissionError("held")
            return real(a, b)
        with mock.patch.object(os, "replace", flaky):
            self.assertTrue(state.write_json_atomic(path, {"a": 1}))
        self.assertEqual(json.loads(Path(path).read_text()), {"a": 1})

    def test_compaction_keeps_pending_so_a_later_yes_approves(self):
        import workbench_session as session
        for forget in (compact.forget_orch, session.forget_reads):
            folder = temp(self)
            with mock.patch.dict(os.environ, WORKBENCH_STATE_DIR=str(folder)):
                path = folder / "orch-a.json"
                path.write_text(json.dumps({"pending": True, "turn_files": ["x"], "denied": ["A"]}), encoding="utf-8")
                forget({"session_id": "a", "source": "compact"})
                self.assertEqual(json.loads(path.read_text()), {"pending": True})


if __name__ == "__main__":
    unittest.main()
