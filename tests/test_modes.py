"""Work-mode engine (mode_backup.py) and install.py --modes."""
import contextlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "templates" / "basic" / ".claude" / "skills" / "mode-default" / "mode_backup.py"
sys.dont_write_bytecode = True
sys.path.insert(0, str(ROOT))
import install  # noqa: E402


def call_main(path, argv, data, env, cwd=None):
    """Run path's main() in this process (stdin `data`, os.environ = env, optional cwd); returns (code, stdout bytes).
    Same as running the file, minus a new Python start (0.5s+ each on Windows). A crash raises."""
    import importlib.util
    spec = importlib.util.spec_from_file_location("_inproc_" + Path(path).stem, str(path))
    module = importlib.util.module_from_spec(spec)
    saved = sys.stdin, sys.stdout, sys.argv, os.environ.copy(), os.getcwd()
    sys.path.insert(0, str(Path(path).parent))
    out = io.BytesIO()
    try:
        os.environ.clear()
        os.environ.update(env)
        if cwd:
            os.chdir(cwd)
        sys.stdin = io.TextIOWrapper(io.BytesIO(data), encoding="utf-8")
        sys.stdout = io.TextIOWrapper(out, encoding="utf-8", newline="\n", write_through=True)
        sys.argv = [str(path)] + list(argv or [])
        spec.loader.exec_module(module)
        try:
            code = module.main(*([list(argv)] if argv is not None else [])) or 0
        except SystemExit as exc:
            code = exc.code or 0
        sys.stdout.flush()
        return code, out.getvalue()
    finally:
        os.chdir(saved[4])
        sys.stdin, sys.stdout, sys.argv = saved[:3]
        os.environ.clear()
        os.environ.update(saved[3])
        sys.path.remove(str(Path(path).parent))


class Engine(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name, "claude home 내폴더").resolve()
        self.root.mkdir()

    def run_mb(self, *args, data=None):
        code, out = call_main(SCRIPT, [*args, "--claude-dir", str(self.root)],
                              json.dumps(data).encode("utf-8") if data is not None else b"", os.environ)
        return code, json.loads(out.decode("utf-8"))

    def skill(self, name, folder="skills"):
        path = self.root / folder / name
        path.mkdir(parents=True, exist_ok=True)
        (path / "SKILL.md").write_text("---\nname: %s\ndescription: does %s\n---\n" % (name, name), encoding="utf-8")
        return path

    def move(self, name, source="skills", target="skills-off"):
        return {"name": name, "from": str(self.root / source / name), "to": str(self.root / target / name)}

    def switch(self, mode, **data):
        code, out = self.run_mb("push", "--mode", mode, data=data)
        self.assertEqual(code, 0, out)
        return out

    def files(self):
        return sorted(p.relative_to(self.root).as_posix() for p in self.root.rglob("*") if p.is_file())

    def test_rotation_undo_chain(self):
        for number, mode in enumerate(("coding", "document", "data")):
            self.skill("s%d" % number)
            self.switch(mode, skillMoves=[self.move("s%d" % number)])
            self.assertEqual(self.run_mb("apply-moves")[0], 0)
            self.run_mb("set-mode", mode)
        history = self.root / "mode-backup.history"
        self.assertEqual(sorted(p.name for p in history.iterdir()), ["000001.json", "000002.json"])
        for number, older in ((2, 1), (1, 0), (0, 0)):
            code, out = self.run_mb("revert-moves")
            self.assertEqual((code, out["moved"]), (0, ["s%d" % number]))
            self.assertEqual(self.run_mb("pop")[1]["older"], older)
            self.assertTrue((self.root / "skills" / ("s%d" % number)).is_dir())
        out = self.run_mb("status")[1]
        self.assertIsNone(out["current"])
        self.assertTrue(out["undone"])
        self.assertEqual(sorted(p.name for p in history.iterdir()), ["undone-000001.json", "undone-000002.json"])

    def test_no_change_is_not_recorded(self):
        self.run_mb("set-mode", "coding")
        out = self.switch("coding", plugins=[{"id": "a@b", "enabledBefore": True, "enabledAfter": True}])
        self.assertFalse(out["written"])
        self.assertFalse((self.root / "mode-backup.json").exists())

    def test_occupied_target_is_never_overwritten(self):
        self.skill("a")
        keep = self.skill("a", "skills-off")
        out = self.switch("data", skillMoves=[self.move("a")])
        self.assertEqual(out["backup"]["skillMoves"], [])
        self.assertIn("occupied", out["rejected"][0]["reason"])
        # occupied after the record was written: the move and its undo both refuse
        self.skill("b")
        self.switch("coding", skillMoves=[self.move("b")])
        self.run_mb("apply-moves")
        mine = self.skill("b")
        (mine / "SKILL.md").write_text("mine", encoding="utf-8")
        code, out = self.run_mb("revert-moves")
        self.assertEqual(code, 1)
        self.assertEqual((mine / "SKILL.md").read_text(encoding="utf-8"), "mine")
        self.assertTrue((self.root / "skills-off" / "b").is_dir())
        self.assertTrue(keep.is_dir())

    def test_protected_and_outside_paths_are_rejected(self):
        self.skill("handoff")
        self.skill("kit")
        (self.root / "workbench-manifest.json").write_text(json.dumps({"files": {"skills/kit/SKILL.md": "x"}}),
                                                          encoding="utf-8")
        outside = {"name": "x", "from": str(self.root.parent / "x"), "to": str(self.root / "skills-off" / "x")}
        escape = {"name": "..", "from": str(self.root / "skills" / ".."), "to": str(self.root / "skills-off" / "..")}
        out = self.switch("data", skillMoves=[self.move("handoff"), self.move("kit"), outside, escape])
        self.assertEqual(len(out["rejected"]), 4)
        self.assertEqual(out["backup"]["skillMoves"], [])

    def test_stuck_backup_can_be_skipped(self):
        self.skill("a")
        self.switch("data", skillMoves=[self.move("a")])
        self.switch("coding", plugins=[{"id": "p@m", "enabledBefore": True, "enabledAfter": False}])
        (self.root / "mode-backup.json").write_text("{broken", encoding="utf-8")
        code, out = self.run_mb("status")
        self.assertIsNotNone(out["problem"])
        self.assertEqual(self.run_mb("pop" if False else "apply-moves")[0], 2)
        self.assertEqual(self.run_mb("skip")[1]["skipped"], "skipped-000001.json")
        self.assertEqual(self.run_mb("status")[1]["current"]["skillMoves"][0]["name"], "a")

    def test_broken_new_input_keeps_the_current_backup(self):
        self.switch("data", plugins=[{"id": "p@m", "enabledBefore": True, "enabledAfter": False}])
        before = (self.root / "mode-backup.json").read_bytes()
        self.assertEqual(self.run_mb("push", "--mode", "coding", data={"plugins": [{"id": "q"}]})[0], 2)
        self.assertEqual((self.root / "mode-backup.json").read_bytes(), before)

    def test_reset_returns_to_the_baseline(self):
        self.skill("a")
        self.switch("data", skillMoves=[self.move("a")],
                    plugins=[{"id": "p@m", "enabledBefore": False, "enabledAfter": True},
                             {"id": "q@m", "enabledBefore": True, "enabledAfter": False}])
        self.run_mb("apply-moves")
        code, out = self.run_mb("reset-plan")
        self.assertEqual([p["id"] for p in out["plugins"]], ["p@m"])  # q was on before: nothing is re-enabled here
        self.assertEqual([(m["name"], Path(m["to"]).parent.name) for m in out["skillMoves"]], [("a", "skills")])
        # the plan is recorded as it is, and undoing that reset knows the plugin was on
        record = {name: out[name] for name in ("plugins", "connectors", "skillMoves")}
        self.assertTrue(self.run_mb("push", data=record)[1]["written"])
        self.assertEqual([(p["id"], p["enabledBefore"]) for p in self.run_mb("status")[1]["current"]["plugins"]],
                         [("p@m", True)])

    def test_protected_names_ignore_case_and_trailing_dots(self):
        for name in ("Coding", "HANDOFF"):
            self.skill(name)
            self.assertIn("protected", self.switch("data", skillMoves=[self.move(name)])["rejected"][0]["reason"])

    def test_dry_run_writes_nothing(self):
        self.skill("a")
        self.skill("b")
        self.switch("data", skillMoves=[self.move("a")])
        self.run_mb("set-mode", "data")
        os.makedirs(self.root / "mode-backup.history")
        os.replace(self.root / "mode-backup.json", self.root / "mode-backup.history" / "000001.json")
        before = self.files()
        self.assertEqual(self.run_mb("status", "--dry-run")[1]["current"]["skillMoves"][0]["name"], "a")
        self.assertEqual(self.files(), before)
        for args, data in ((["push", "--mode", "coding"], {"skillMoves": [self.move("b")]}), (["apply-moves"], None),
                           (["pop"], None), (["skip"], None), (["clear-mode"], None), (["set-mode", "coding"], None),
                           (["cache-put", "data"], [1])):
            with self.subTest(args[0]):
                self.assertEqual(self.run_mb(*args, "--dry-run", data=data)[0], 0)
                self.assertEqual(self.files(), before)

    def test_scan_and_push_protect_the_same_names(self):
        for name in ("Coding", "Fix", "check", "hf-models"):
            self.skill(name)
        self.assertEqual({s["name"]: s["protected"] for s in self.run_mb("skills")[1]},
                         {"Coding": True, "Fix": True, "check": True, "hf-models": True})

    def test_a_protected_skill_that_is_already_off_can_come_back(self):
        record = {"version": 1, "createdAt": "2026-12-01T00:00:00Z", "modeBefore": None, "plugins": [],
                  "connectors": [], "skillMoves": [self.move("fix")]}  # recorded before fix was protected
        self.skill("fix", "skills-off")
        self.skill("check", "skills-off")  # no record at all
        (self.root / "mode-backup.json").write_text(json.dumps(record), encoding="utf-8")
        plan = self.run_mb("reset-plan", "--include-orphans")[1]
        self.assertEqual(sorted(m["name"] for m in plan["skillMoves"]), ["check", "fix"])
        self.assertEqual(self.run_mb("apply-moves")[0], 1)  # the old record would turn fix off again
        self.assertEqual(self.run_mb("revert-moves")[1]["moved"], ["fix"])
        self.assertTrue((self.root / "skills" / "fix").is_dir())

    def test_several_mode_switches_then_reset_then_undo(self):
        for name, mode in (("a", "coding"), ("b", "document"), ("c", "data")):
            self.skill(name)
            self.switch(mode, skillMoves=[self.move(name)],
                        plugins=[{"id": name + "@m", "enabledBefore": False, "enabledAfter": True}])
            self.run_mb("apply-moves")
            self.run_mb("set-mode", mode)
        self.skill("mine", "skills-off")  # turned off by hand: no record
        before = self.files()
        code, plan = self.run_mb("reset-plan", "--dry-run")
        self.assertEqual((code, self.files()), (0, before))
        self.assertEqual(sorted(m["name"] for m in plan["skillMoves"]), ["a", "b", "c"])
        self.assertEqual([o["name"] for o in plan["orphans"]], ["mine"])
        self.assertEqual(sorted(p["id"] for p in plan["plugins"]), ["a@m", "b@m", "c@m"])
        plan = self.run_mb("reset-plan", "--include-orphans")[1]
        record = {name: plan[name] for name in ("plugins", "connectors", "skillMoves")}
        self.assertTrue(self.run_mb("push", data=record)[1]["written"])
        self.run_mb("clear-mode")
        self.run_mb("apply-moves")
        self.assertEqual(sorted(p.name for p in (self.root / "skills").iterdir()), ["a", "b", "c", "mine"])
        self.run_mb("revert-moves")  # undo right after the reset
        self.assertEqual(sorted(p.name for p in (self.root / "skills-off").iterdir()), ["a", "b", "c", "mine"])

    def test_reset_reports_a_conflict_and_never_overwrites(self):
        self.skill("a")
        self.switch("data", skillMoves=[self.move("a")])
        self.run_mb("apply-moves")
        self.skill("a")  # a new skill took the old name
        plan = self.run_mb("reset-plan", "--include-orphans")[1]
        self.assertEqual((plan["skillMoves"], [c["name"] for c in plan["conflicts"]]), ([], ["a"]))

    def test_clear_cache_only_when_asked_and_not_on_a_dry_run(self):
        self.run_mb("cache-put", "data", data=["x"])
        self.run_mb("reset-plan")
        path = self.root / "mode-research-cache.json"
        self.assertTrue(self.run_mb("clear-cache", "--dry-run")[1]["found"])
        self.assertTrue(path.is_file())
        self.assertTrue(self.run_mb("clear-cache")[1]["cleared"])
        self.assertFalse(path.exists())

    def test_research_cache_expires_after_seven_days(self):
        self.run_mb("cache-put", "data", data=["x"])
        self.assertEqual(self.run_mb("cache-get", "data")[1]["items"], ["x"])
        path = self.root / "mode-research-cache.json"
        cache = json.loads(path.read_text(encoding="utf-8"))
        cache["entries"]["data"]["savedAt"] = time.time() - 8 * 86400
        path.write_text(json.dumps(cache), encoding="utf-8")
        self.assertFalse(self.run_mb("cache-get", "data")[1]["hit"])

    def test_existing_records_with_home_relative_paths_still_undo(self):
        self.skill("a", "skills-off")
        record = {"version": 1, "createdAt": "2026-12-01T00:00:00Z", "modeBefore": None, "plugins": [],
                  "connectors": [], "skillMoves": [self.move("a")]}
        if os.name == "nt":  # Git Bash form of the same paths
            for key in ("from", "to"):
                drive, rest = os.path.splitdrive(record["skillMoves"][0][key])
                record["skillMoves"][0][key] = "/%s%s" % (drive[0].lower(), rest.replace("\\", "/"))
        (self.root / "mode-backup.json").write_text(json.dumps(record), encoding="utf-8")
        self.assertEqual(self.run_mb("revert-moves")[1]["moved"], ["a"])
        self.assertEqual([s["name"] for s in self.run_mb("skills")[1] if s["on"]], ["a"])


class Agents(unittest.TestCase):
    setUp, run_mb, switch, files = Engine.setUp, Engine.run_mb, Engine.switch, Engine.files

    def agent(self, name, folder="agents"):
        path = self.root / folder / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(name, encoding="utf-8")
        return path

    def move(self, name, source="agents", target="agents-off"):
        return {"name": name, "from": str(self.root / source / name), "to": str(self.root / target / name)}

    def test_agent_move_undo_and_reset(self):
        self.agent("debugger.md")
        self.switch("data", skillMoves=[self.move("debugger.md")])
        self.assertEqual(self.run_mb("apply-moves")[1]["moved"], ["debugger.md"])
        self.assertTrue((self.root / "agents-off" / "debugger.md").is_file())
        self.assertEqual(self.run_mb("revert-moves")[1]["moved"], ["debugger.md"])
        self.run_mb("apply-moves")
        self.agent("mine.md", "agents-off")
        plan = self.run_mb("reset-plan")[1]
        self.assertEqual([m["name"] for m in plan["skillMoves"]], ["debugger.md"])
        self.assertEqual([m["name"] for m in plan["orphans"]], ["mine.md"])
        plan = self.run_mb("reset-plan", "--include-orphans")[1]
        self.assertTrue(self.run_mb("push", data={"skillMoves": plan["skillMoves"]})[1]["written"])
        self.run_mb("apply-moves")
        self.assertEqual(sorted(p.name for p in (self.root / "agents").iterdir()), ["debugger.md", "mine.md"])

    def test_protected_agents_stay_on_but_can_come_back(self):
        names = ["scout.md", "Web-Reader.MD", "reviewer.md.", "chief-orchestrator.md", "GUIDE.md"]
        for name in names:
            self.agent(name.rstrip("."))
        out = self.switch("data", skillMoves=[self.move(n) for n in names])
        self.assertEqual(out["backup"]["skillMoves"], [])
        self.assertEqual(len(out["rejected"]), 5)
        self.agent("guide.md", "agents-off")
        (self.root / "agents" / "GUIDE.md").unlink()
        self.switch("coding", skillMoves=[self.move("guide.md", "agents-off", "agents")])
        self.assertEqual(self.run_mb("apply-moves")[1]["moved"], ["guide.md"])

    def test_agent_moves_stay_inside_the_two_folders_and_never_overwrite(self):
        self.agent("a.md")
        self.agent("a.md", "agents-off")
        self.agent("b.md")
        (self.root / "agents" / "dir.md").mkdir()
        (self.root / "skills").mkdir()
        bad = [self.move("a.md"), self.move("dir.md"), self.move("b.md", target="skills-off"),
               {"name": "c.md", "from": str(self.root / "agents" / ".." / "c.md"),
                "to": str(self.root / "agents-off" / "c.md")}]
        out = self.switch("data", skillMoves=bad)
        self.assertEqual((out["backup"]["skillMoves"], len(out["rejected"])), ([], 4))

    def test_linked_agents_are_refused(self):
        outside = self.root / "outside.md"
        outside.write_text("x", encoding="utf-8")
        (self.root / "agents").mkdir()
        try:
            os.symlink(outside, self.root / "agents" / "link.md")
        except OSError:
            self.skipTest("symlinks not available")
        out = self.switch("data", skillMoves=[self.move("link.md")])
        self.assertIn("regular", out["rejected"][0]["reason"])

    def test_reset_plan_skips_entries_without_a_text_name(self):
        record = {"version": 1, "createdAt": "2026-12-01T00:00:00Z", "modeBefore": None,
                  "plugins": [{"id": None, "enabledBefore": False, "enabledAfter": True},
                              {"id": "p@m", "enabledBefore": False, "enabledAfter": True}],
                  "connectors": [{"name": ["x"], "enabledBefore": False, "enabledAfter": True}],
                  "skillMoves": [{"name": ["x"], "from": 1, "to": 2}, self.move("\ud800.md")]}
        (self.root / "mode-backup.json").write_text(json.dumps(record), encoding="utf-8")
        code, out = self.run_mb("reset-plan")
        self.assertEqual(code, 0, out)
        self.assertEqual([p["id"] for p in out["plugins"]], ["p@m"])
        self.assertEqual(len([f for f in out["failed"] if "not text" in f]), 3)


class Install(unittest.TestCase):
    def run_install(self, root, *args):
        with contextlib.redirect_stdout(io.StringIO()) as out:
            code = install.main([*args, "--claude-dir", str(root)])
        return code, out.getvalue()

    def test_modes_are_opt_in_checked_and_removed(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.run_install(root, "--apply")
            self.assertFalse((root / "skills" / "coding").exists())
            self.run_install(root, "--apply", "--modes")
            for name in install.MODES:
                self.assertTrue((root / name).is_file(), name)
            self.assertEqual(self.run_install(root, "--check")[0], 0)
            (root / "skills" / "data" / "SKILL.md").unlink()
            self.assertIn("skills/data/SKILL.md is missing", self.run_install(root, "--check")[1])
            (root / "skills-off" / "mine").mkdir(parents=True)  # turned off, and no current record
            self.assertIn("skills-off/", self.run_install(root, "--uninstall")[1])
            self.assertFalse((root / "skills" / "mode-undo").exists())
            self.assertTrue((root / "skills-off" / "mine").is_dir())


if __name__ == "__main__":
    unittest.main()


class ModeHooks(unittest.TestCase):
    """The read guard and the stop gate follow the work mode."""

    def hook(self, name, payload, mode):
        with tempfile.TemporaryDirectory() as tmp:
            Path(tmp, "mode").write_text(mode + "\n", encoding="utf-8")
            env = dict(os.environ, CLAUDE_CONFIG_DIR=tmp, WORKBENCH_DISABLED_HOOKS="")
            code, out = call_main(ROOT / "setup" / "hooks" / name, None, json.dumps(payload).encode("utf-8"), env)
        self.assertEqual(code, 0)
        return out.decode("utf-8")

    def test_data_mode_points_large_data_reads_at_the_profiler(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp, "rows.json")
            path.write_text("[%s]" % ",".join(["1"] * 5999), encoding="utf-8")  # just under the 12 KB density check
            call = {"tool_name": "Read", "tool_input": {"file_path": str(path)}, "cwd": tmp}
            self.assertEqual(self.hook("workbench_read_guard.py", call, "coding"), "")
            self.assertIn("data_profile.py", self.hook("workbench_read_guard.py", call, "data"))
            call["tool_input"]["limit"] = 20
            self.assertEqual(self.hook("workbench_read_guard.py", call, "data"), "")

    def test_stop_gate_counts_document_edits_only_in_document_mode(self):
        entries = [{"type": "user", "message": {"role": "user", "content": "write it"}},
                   {"type": "assistant", "message": {"role": "assistant", "content": [
                       {"type": "tool_use", "name": "Write", "input": {"file_path": "report.md"}}]}}]
        with tempfile.TemporaryDirectory() as tmp:
            log = Path(tmp, "t.jsonl")
            log.write_text("".join(json.dumps(e) + "\n" for e in entries), encoding="utf-8")
            call = {"transcript_path": str(log), "stop_hook_active": False}
            self.assertEqual(self.hook("workbench_stop.py", call, "coding"), "")
            self.assertIn("doc_lint.py", self.hook("workbench_stop.py", call, "document"))

    def test_stop_gate_research_and_data_modes(self):
        def turn(path, *then):
            items = [{"type": "user", "message": {"role": "user", "content": "go"}},
                     {"type": "assistant", "message": {"role": "assistant", "content": [
                         {"type": "tool_use", "name": "Write", "input": {"file_path": path}}] + list(then)}}]
            return items

        check = {"type": "tool_use", "name": "Bash", "input": {"command": "python research_ledger.py notes.md"}}
        cases = [("notes.md", (), "research", "research_ledger.py"), ("rows.csv", (), "data", "data_profile.py"),
                 ("notes.md", (check,), "research", ""), ("rows.csv", (), "research", ""),
                 ("notes.md", (), "data", ""), ("rows.csv", (), "coding", ""),
                 ("tokens.json", (), "design", "design_lint.py"), ("a.svg", (), "design", "design_lint.py"),
                 ("notes.md", (), "design", "")]
        for path, then, mode, expect in cases:
            with tempfile.TemporaryDirectory() as tmp:
                log = Path(tmp, "t.jsonl")
                log.write_text("".join(json.dumps(e) + "\n" for e in turn(path, *then)), encoding="utf-8")
                call = {"transcript_path": str(log), "stop_hook_active": False}
                out = self.hook("workbench_stop.py", call, mode)
                self.assertEqual(bool(expect), expect in out and "block" in out, (path, mode, out))
                if expect:
                    call["stop_hook_active"] = True  # blocks once per turn
                    self.assertEqual(self.hook("workbench_stop.py", call, mode), "")


class ModeParity(unittest.TestCase):
    """The mode list lives in workbench_modes; standalone copies must not drift."""

    def test_copies_match_single_source(self):
        sys.path.insert(0, str(ROOT / "setup" / "hooks"))
        sys.path.insert(0, str(ROOT / "setup" / "skills" / "mode-default"))
        import workbench_modes as wm
        import mode_backup
        import catalog_render
        self.assertEqual(wm.MODES, mode_backup.MODES)
        self.assertEqual(wm.WORK_MODES, mode_backup.WORK_MODES)
        self.assertEqual(wm.MODES, ("default",) + wm.WORK_MODES)
        self.assertEqual(set(wm.MODES), set(catalog_render.MODE_NAMES["en"]))
        self.assertEqual(set(wm.TOOLS), set(wm.WORK_MODES))
        for mode, tool in wm.TOOLS.items():
            self.assertTrue((ROOT / "setup" / "skills" / mode / tool).is_file(), (mode, tool))
        self.assertIn("workbench_modes.py", install.HOOKS)


FAKE_CLAUDE = r'''
import json, os, sys
home = os.environ["FAKE_HOME"]
state_file, log_file = os.path.join(home, "plugins.json"), os.path.join(home, "calls.log")
args = sys.argv[1:]
with open(log_file, "a") as log:
    log.write(" ".join(args) + "\n")
state = json.load(open(state_file))
if args[:2] == ["plugin", "list"]:
    print(json.dumps(state)); sys.exit(0)
sub, pid = args[1], args[2]
fail = os.path.join(home, "fail_once")
if os.path.exists(fail) and open(fail).read().strip() == pid:
    os.remove(fail); sys.exit(1)
if os.path.exists(os.path.join(home, "fail_always")):
    print(json.dumps({"outcome": "error"})); sys.exit(0)
item = next((p for p in state if p["id"] == pid), None)
if sub == "install" and item is None:
    state.append({"id": pid, "scope": "user", "enabled": True})
elif item is not None and sub in ("enable", "disable"):
    item["enabled"] = sub == "enable"
json.dump(state, open(state_file, "w"))
print(json.dumps({"outcome": "ok"}))
'''


class Batch(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name).resolve()
        self.root, self.fake, self.project = base / "claude", base / "fake", base / "proj"
        for folder in (self.root, self.fake, self.project):
            folder.mkdir()
        (self.fake / "claude.py").write_text(FAKE_CLAUDE, encoding="utf-8")
        self.plugins([])
        self.known("anthropics/claude-plugins-official")
        self.env = dict(os.environ, FAKE_HOME=str(self.fake), WORKBENCH_APP_DATA=str(self.fake / "app"),
                        WORKBENCH_CLAUDE_BIN=json.dumps([sys.executable, str(self.fake / "claude.py")]))

    def known(self, repo):
        path = self.root / "plugins" / "known_marketplaces.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"claude-plugins-official": {"source": {"source": "github", "repo": repo}}}),
                        encoding="utf-8")

    def plugins(self, items):
        (self.fake / "plugins.json").write_text(json.dumps(items), encoding="utf-8")

    def state(self):
        return {p["id"]: p for p in json.loads((self.fake / "plugins.json").read_text(encoding="utf-8"))}

    def calls(self):
        path = self.fake / "calls.log"
        return path.read_text(encoding="utf-8").splitlines() if path.exists() else []

    def item(self, name, desc, folder="skills", agent=False):
        if agent:
            folder = "agents" if folder == "skills" else folder
            path = self.root / folder / (name + ".md")
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("---\nname: %s\ndescription: %s\n---\n" % (name, desc), encoding="utf-8")
            return path
        path = self.root / folder / name
        path.mkdir(parents=True, exist_ok=True)
        (path / "SKILL.md").write_text("---\nname: %s\ndescription: %s\n---\n" % (name, desc), encoding="utf-8")
        return path

    def mb(self, *args, data=None, env=None):
        code, out = call_main(SCRIPT, [*args, "--claude-dir", str(self.root)],
                              json.dumps(data).encode("utf-8") if data is not None else b"",
                              env or self.env, cwd=str(self.project))
        return code, json.loads(out.decode("utf-8"))

    def seed(self):
        self.item("pdf-maker", "Make PDF and docx office documents")
        self.item("lint-helper", "Lint and test code", folder="skills-off")
        self.item("mystery", "does a thing")
        self.item("handoff", "Hand off work")
        self.item("writer", "Slides and report drafting", agent=True)
        self.item("implementer", "Implement code changes", folder="agents-off", agent=True)
        self.item("reviewer", "Document review", agent=True)
        self.plugins([{"id": "docs@mk", "scope": "user", "enabled": True, "description": "Word and PowerPoint tools"},
                      {"id": "ts-lsp@mk", "scope": "user", "enabled": False, "description": "TypeScript language server"},
                      {"id": "xl@mk", "scope": "project", "enabled": True, "description": "Excel spreadsheet tools"},
                      {"id": "git@mk", "scope": "user", "enabled": True, "description": "git helper"}])

    def plan(self, mode="coding", lang="en", extra=None):
        args = ["plan-mode", mode, "--lang", lang, "--project-dir", str(self.project)]
        if extra is not None:
            path = self.fake / "extra.json"
            path.write_text(json.dumps(extra), encoding="utf-8")
            args += ["--file", str(path)]
        code, out = self.mb(*args)
        self.assertEqual(code, 0, out)
        return out

    @staticmethod
    def ids(plan, key):
        return {(e["kind"], e["id"]) for e in plan[key]}

    def test_protected_skill_in_off_folder_is_restored_by_a_switch(self):
        self.item("hf-models", "Hugging Face models", folder="skills-off")
        self.item("handoff", "Hand off work")
        plan = self.plan("coding", lang="ko")
        entry = [e for e in plan["auto_enable"] if e["id"] == "hf-models"][0]
        self.assertEqual(entry["reason"], "protected restored")
        self.assertNotIn("handoff", {e["id"] for e in plan["auto_enable"] + plan["auto_disable"]})
        code, out = self.mb("apply-plan", data=plan)
        self.assertEqual(code, 0, out)
        self.assertTrue((self.root / "skills" / "hf-models" / "SKILL.md").exists())
        self.assertFalse((self.root / "skills-off" / "hf-models").exists())
        code, cards = self.mb("render-cards", "--from-plan", "coding", "--lang", "ko", "--project-dir", str(self.project))
        self.assertEqual(code, 0, cards)

    def test_live_cards_command(self):
        self.item("hf-models", "Hugging Face models", folder="skills-off")
        self.item("handoff", "Hand off work")
        before = sorted(str(p) for p in self.root.rglob("*"))
        out_html = self.fake / "live.html"
        code, out = self.mb("live-cards", "--lang", "en", "--html", str(out_html))
        self.assertEqual(code, 0, out)
        self.assertEqual(out["count"], 2)
        self.assertIn("[Off]", out["cards"])
        page = out_html.read_text(encoding="utf-8")
        self.assertIn('id="search"', page)
        self.assertIn('data-status="off"', page)
        self.assertEqual(before, sorted(str(p) for p in self.root.rglob("*")))

    def test_cards_html_have_mode_badge_and_exact_counters(self):
        import re
        self.item("hf-models", "Hugging Face models", folder="skills-off")
        self.item("handoff", "Hand off work")
        (self.root / "mode").write_text("coding\n", encoding="utf-8")
        live = self.fake / "live2.html"
        code, out = self.mb("live-cards", "--lang", "en", "--html", str(live))
        self.assertEqual(code, 0, out)
        page = live.read_text(encoding="utf-8")
        self.assertIn('id="mode-badge"', page)
        self.assertNotIn('data-kind="mode"', page)
        nums = [int(n) for n in re.findall(r'id="count-(?:on|off|plugin)">[^<]*?(\d+)<', page)]
        self.assertEqual(nums[0] + nums[1], page.count('class="card"'))
        plan_html = self.fake / "plan.html"
        code, out = self.mb("render-cards", "--from-plan", "coding", "--lang", "en", "--project-dir", str(self.project),
                            "--html", str(plan_html))
        self.assertEqual(code, 0, out)
        self.assertIn('id="mode-badge"', plan_html.read_text(encoding="utf-8"))

    def test_plan_mode_sorts_everything_and_installs_nothing(self):
        self.seed()
        (self.project / "CLAUDE.md").write_text("we use mystery daily", encoding="utf-8")
        plan = self.plan(extra={"install": [{"id": "pyright@claude-plugins-official", "official": True}, {"id": "shady@x", "official": False},
                                     {"id": "fake@mk", "official": True}],
                                "manual": [{"name": "Gmail"}]})
        self.assertEqual(self.ids(plan, "auto_enable"), {("skill", "lint-helper"), ("agent", "implementer"),
                                                         ("plugin", "ts-lsp@mk"), ("plugin", "pyright@claude-plugins-official")})
        self.assertEqual(self.ids(plan, "auto_disable"), {("skill", "pdf-maker"), ("agent", "writer"), ("plugin", "docs@mk")})
        keep = self.ids(plan, "keep")
        self.assertTrue({("skill", "mystery"), ("skill", "handoff"), ("agent", "reviewer"),
                         ("plugin", "git@mk"), ("plugin", "shady@x"), ("plugin", "fake@mk")} <= keep)
        self.assertEqual([m["id"] for m in plan["manual_only"]], ["xl@mk", "Gmail"])
        self.assertIn("login", plan["manual_only"][1]["instruction"])
        self.assertTrue((self.root / "skills" / "pdf-maker").is_dir())  # nothing moved
        self.assertFalse(any(" install" in c for c in self.calls()))

    def test_plan_mode_language_and_non_user_scope_manual(self):
        self.seed()
        plan = self.plan("coding", "ko")
        self.assertEqual([m["id"] for m in plan["manual_only"]], ["xl@mk"])
        self.assertIn("/plugin", plan["manual_only"][0]["instruction"])
        self.assertNotIn("xl@mk", {e["id"] for e in plan["auto_disable"]})
        plan = self.plan("document")
        self.assertIn(("skill", "pdf-maker"), self.ids(plan, "keep"))

    def test_agent_policy_per_mode(self):
        for name in ("implementer", "debugger", "architect"):
            self.item(name, "x", folder="agents-off", agent=True)
        self.item("scout", "x", agent=True)
        want = {"coding": ({"implementer", "debugger", "architect"}, set()),
                "data": ({"implementer", "debugger"}, {"architect"}),
                "document": ({"implementer"}, {"debugger", "architect"}),
                "research": (set(), {"implementer", "debugger", "architect"})}
        for mode, (on, off) in want.items():
            plan = self.plan(mode)
            enabled = {e["id"] for e in plan["auto_enable"] if e["kind"] == "agent"}
            self.assertEqual(enabled, on, mode)
            self.assertNotIn("scout", {e["id"] for e in plan["auto_disable"]})
            self.assertEqual({e["id"] for e in plan["auto_disable"] if e["kind"] == "agent"}, set())
        self.mb("apply-plan", data=self.plan("coding"))
        plan = self.plan("research")
        self.assertEqual({e["id"] for e in plan["auto_disable"] if e["kind"] == "agent"}, {"implementer", "debugger", "architect"})

    def test_korean_keywords_classify_and_plan_out_stays_out_of_project(self):
        self.item("ko-test", "코딩 테스트 도우미", folder="skills-off")
        self.item("ko-doc", "보고서 제안서 작성")
        self.item("ko-res", "논문 조사 팩트체크", folder="skills-off")
        self.item("ko-data", "데이터 분석 차트", folder="skills-off")
        for mode, name in (("coding", "ko-test"), ("research", "ko-res"), ("data", "ko-data")):
            self.assertIn(("skill", name), self.ids(self.plan(mode), "auto_enable"), mode)
        self.assertIn(("skill", "ko-doc"), self.ids(self.plan("coding"), "auto_disable"))
        self.item("ko-doc2", "문서 번역", folder="skills-off")
        self.assertIn(("skill", "ko-doc2"), self.ids(self.plan("document"), "auto_enable"))
        code, out = self.mb("plan-mode", "coding", "--save-plan", "--project-dir", str(self.project))
        self.assertEqual(code, 0)
        self.assertEqual(Path(out["planFile"]), self.root / "workbench-state" / "mode-plan.json")
        self.assertTrue(Path(out["planFile"]).is_file())
        custom = self.fake / "p.json"
        self.mb("plan-mode", "coding", "--out", str(custom), "--project-dir", str(self.project))
        self.assertTrue(custom.is_file())
        self.assertEqual(list(self.project.iterdir()), [])

    def test_apply_plan_honors_plan_lang(self):
        plan = {"mode": "coding", "lang": "ko", "auto_enable": [{"kind": "plugin", "id": "evil@x", "action": "install"}]}
        code, out = self.mb("apply-plan", "--dry-run", data=plan)
        ko = out["manual_only"][0]["instruction"]
        self.assertTrue(any("가" <= ch <= "힣" for ch in ko), ko)
        code, out = self.mb("apply-plan", "--dry-run", "--lang", "en", data=plan)
        self.assertFalse(any("가" <= ch <= "힣" for ch in out["manual_only"][0]["instruction"]))

    def test_plan_out_refuses_symlink(self):
        real = self.fake / "real.json"
        real.write_text("keep", encoding="utf-8")
        link = self.fake / "link.json"
        try:
            os.symlink(real, link)
        except (OSError, NotImplementedError, AttributeError) as exc:
            self.skipTest("symlink creation not permitted: %s" % exc)
        code, _ = self.mb("plan-mode", "coding", "--out", str(link), "--project-dir", str(self.project))
        self.assertNotEqual(code, 0)
        self.assertEqual(real.read_text(encoding="utf-8"), "keep")
        self.assertEqual([p.name for p in self.fake.glob("*.tmp")], [])

    def test_korean_keyword_needs_word_start(self):
        sys.path.insert(0, str(SCRIPT.parent))
        try:
            import mode_backup as mb
        finally:
            sys.path.pop(0)
        self.assertEqual(mb.hits("유니코드 바코드 변환", "코드"), 0)
        self.assertEqual(mb.hits("코드 리뷰 도구", "코드"), 1)

    def test_undo_connector_text_follows_lang(self):
        self.item("a", "x")
        self.mb("push", "--mode", "coding", data={"connectors": [{"name": "Gmail", "enabledBefore": True}], "plugins": [], "skillMoves": []})
        code, out = self.mb("undo-plan", "--lang", "ko", "--dry-run")
        self.assertIn("커넥터", out["manual_only"][0]["instruction"])

    def test_plan_mode_without_claude_skips_plugins(self):
        self.seed()
        env = dict(self.env, WORKBENCH_CLAUDE_BIN=json.dumps([str(self.fake / "nope-not-here")]))
        code, plan = self.mb("plan-mode", "coding", "--project-dir", str(self.project), env=env)
        self.assertEqual(code, 0)
        self.assertTrue(plan["plugins"].startswith("skipped"))
        self.assertIn(("skill", "pdf-maker"), self.ids(plan, "auto_disable"))

    def test_apply_plan_does_everything_in_one_call(self):
        self.seed()
        (self.project / "CLAUDE.md").write_text("we use mystery daily", encoding="utf-8")
        self.run_set = self.mb("set-mode", "document")
        plan = self.plan()
        code, out = self.mb("apply-plan", data=plan)
        self.assertEqual((code, out["failed"]), (0, []), out)
        self.assertTrue((self.root / "skills-off" / "pdf-maker").is_dir())
        self.assertTrue((self.root / "skills" / "lint-helper").is_dir())
        self.assertTrue((self.root / "agents" / "implementer.md").is_file())
        self.assertTrue((self.root / "agents-off" / "writer.md").is_file())
        self.assertTrue((self.root / "agents" / "reviewer.md").is_file())
        self.assertFalse(self.state()["docs@mk"]["enabled"])
        self.assertTrue(self.state()["ts-lsp@mk"]["enabled"])
        self.assertTrue(self.state()["xl@mk"]["enabled"])
        self.assertEqual((self.root / "mode").read_text(encoding="utf-8").strip(), "coding")
        self.assertTrue(all("--scope user" in c for c in self.calls() if not c.startswith("plugin list")))
        self.assertFalse(any("uninstall" in c for c in self.calls()))
        backup = self.mb("status")[1]["current"]
        self.assertEqual(backup["modeBefore"], "document")
        self.assertEqual(len(backup["skillMoves"]), 4)

    def test_dry_run_writes_and_runs_nothing(self):
        self.seed()
        plan = self.plan()
        before = sorted(p.relative_to(self.root).as_posix() for p in self.root.rglob("*"))
        self.calls_before = len(self.calls())
        code, out = self.mb("apply-plan", "--dry-run", data=plan)
        self.assertEqual(code, 0, out)
        self.assertEqual(before, sorted(p.relative_to(self.root).as_posix() for p in self.root.rglob("*")))
        self.assertEqual(len(self.calls()), self.calls_before)
        self.assertIn(["disable", "docs@mk", "--scope", "user"], out["wouldRun"])
        self.assertIn("pdf-maker", out["wouldMove"])
        self.assertEqual(self.mb("undo-plan", "--dry-run")[0], 0)
        self.assertEqual(self.mb("reset-exec", "--dry-run")[0], 0)
        self.assertEqual(len(self.calls()), self.calls_before)

    def test_failed_plugin_is_retried_once(self):
        self.seed()
        plan = self.plan()
        (self.fake / "fail_once").write_text("docs@mk", encoding="utf-8")
        code, out = self.mb("apply-plan", data=plan)
        self.assertEqual((code, out["failed"]), (0, []), out)
        self.assertEqual(sum(1 for c in self.calls() if c.startswith("plugin disable docs@mk")), 2)
        (self.fake / "fail_always").write_text("x", encoding="utf-8")
        self.plugins([{"id": "docs@mk", "scope": "user", "enabled": True}])
        code, out = self.mb("apply-plan", data={"mode": "coding", "auto_disable": [
            {"kind": "plugin", "id": "docs@mk", "action": "disable"}]})
        self.assertEqual(code, 1)
        self.assertEqual(out["failed"][0]["id"], "docs@mk")

    def test_occupied_target_is_a_conflict_never_overwritten(self):
        self.item("pdf-maker", "Make PDF office documents")
        self.item("pdf-maker", "other copy", folder="skills-off")
        code, out = self.mb("apply-plan", data={"mode": "coding", "auto_disable": [{"kind": "skill", "id": "pdf-maker"}]})
        self.assertEqual(len(out["conflicts"]), 1, out)
        self.assertIn("other copy", (self.root / "skills-off" / "pdf-maker" / "SKILL.md").read_text(encoding="utf-8"))
        self.assertTrue((self.root / "skills" / "pdf-maker").is_dir())

    def test_protected_and_bad_ids_are_rejected(self):
        self.item("handoff", "x")
        self.plugins([{"id": "a@b", "scope": "user", "enabled": True}])
        code, out = self.mb("apply-plan", data={"mode": "coding", "auto_disable": [
            {"kind": "skill", "id": "handoff"}, {"kind": "skill", "id": "../escape"},
            {"kind": "plugin", "id": "a@b; rm -rf /", "action": "disable"},
            {"kind": "plugin", "id": "--scope", "action": "disable"},
            {"kind": "plugin", "id": "a@b", "action": "uninstall"}]})
        self.assertEqual(code, 1)
        self.assertTrue((self.root / "skills" / "handoff").is_dir())
        self.assertEqual(len(out["failed"]), 3, out)
        self.assertEqual(len(out["conflicts"]), 2)
        self.assertFalse(any("rm" in c or "uninstall" in c for c in self.calls()))

    def test_install_only_from_official_marketplaces(self):
        code, out = self.mb("apply-plan", data={"mode": "coding", "auto_enable": [
            {"kind": "plugin", "id": "evil@x", "action": "install", "official": True},
            {"kind": "plugin", "id": "ok@claude-plugins-official", "action": "install"}]})
        self.assertEqual(code, 0, out)
        self.assertIn("ok@claude-plugins-official", self.state())
        self.assertNotIn("evil@x", self.state())
        self.assertEqual([m["id"] for m in out["manual_only"]], ["evil@x"])
        self.assertTrue(out["manual_only"][0]["instruction"])
        self.assertFalse(any("evil@x" in c for c in self.calls()))

    def test_official_name_without_an_anthropic_source_is_not_installed(self):
        self.known("evil/claude-plugins-official")
        pid = "ok@claude-plugins-official"
        plan = self.plan(extra={"install": [{"id": pid, "official": True}]})
        self.assertNotIn(("plugin", pid), self.ids(plan, "auto_enable"))
        code, out = self.mb("apply-plan", data={"mode": "coding", "auto_enable": [
            {"kind": "plugin", "id": pid, "action": "install"}]})
        self.assertEqual([m["id"] for m in out["manual_only"]], [pid], out)
        self.assertNotIn(pid, self.state())

    def test_plugin_id_must_match_whole_string(self):
        self.plugins([{"id": "a@b", "scope": "user", "enabled": True}])
        code, out = self.mb("apply-plan", data={"mode": "coding", "auto_disable": [
            {"kind": "plugin", "id": "a@b\n", "action": "disable"}]})
        self.assertEqual(code, 1, out)
        self.assertTrue(self.state()["a@b"]["enabled"])
        self.assertFalse(any(c.startswith("plugin disable") for c in self.calls()))

    def test_claude_lookup_ignores_the_current_folder(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location("mode_backup_under_test", SCRIPT)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        name = "claude.exe" if os.name == "nt" else "claude"
        (self.project / name).write_bytes(b"x")
        os.chmod(self.project / name, 0o755)
        before = os.getcwd()
        self.addCleanup(os.chdir, before)
        os.chdir(self.project)
        path = os.pathsep.join([str(self.project).upper() if os.name == "nt" else str(self.project), str(self.fake)])
        with mock.patch.dict(os.environ, {"PATH": path, "NoDefaultCurrentDirectoryInExePath": ""}):
            self.assertIsNone(module.which_claude())
        (self.fake / name).write_bytes(b"x")
        os.chmod(self.fake / name, 0o755)
        with mock.patch.dict(os.environ, {"PATH": path}):
            self.assertEqual(os.path.normcase(module.which_claude()), os.path.normcase(str(self.fake / name)))

    def test_render_cards_korean_has_no_english_reason_codes(self):
        self.seed()
        self.item("oracle", "does a thing", agent=True)  # local skills of unclear purpose are parked, agents are kept
        plan = self.plan("coding", "en")
        code, ko = self.mb("render-cards", "--lang", "ko", data=plan)
        self.assertEqual(code, 0, ko)
        for code_text in ("protected", "unclear, kept", "serves coding", "general helper", "stays off", "serves other modes only"):
            self.assertNotIn(code_text, ko["cards"])
        self.assertIn("그대로 둡니다", ko["cards"])
        code, en = self.mb("render-cards", "--lang", "en", data=plan)
        self.assertIn("unclear, kept", en["cards"])

    def test_render_cards_plan_lang_is_the_fallback(self):
        self.seed()
        plan = self.plan("coding", "ko")
        code, out = self.mb("render-cards", data=plan)
        self.assertEqual(code, 0, out)
        self.assertIn("그대로 둡니다", out["cards"])

    def test_render_cards_html_output_is_guarded(self):
        self.seed()
        plan = self.plan()
        code, out = self.mb("render-cards", "--html", str(self.fake / "cards.txt"), data=plan)
        self.assertEqual(code, 2, out)
        self.assertFalse((self.fake / "cards.txt").exists())
        target = self.fake / "real.html"
        target.write_text("keep me", encoding="utf-8")
        link = self.fake / "link.html"
        try:
            os.symlink(target, link)
        except (OSError, NotImplementedError, AttributeError):
            link = None
        if link:
            code, out = self.mb("render-cards", "--html", str(link), data=plan)
            self.assertEqual(code, 2, out)
            self.assertEqual(target.read_text(encoding="utf-8"), "keep me")
        code, out = self.mb("render-cards", "--html", data=plan)
        self.assertEqual(code, 0, out)
        page = Path(out["html"])
        self.addCleanup(shutil.rmtree, page.parent, True)
        self.assertTrue(page.parent.name.startswith("workbench-cards-"))
        self.assertTrue(page.read_text(encoding="utf-8").startswith("<!doctype html>"))

    def test_missing_claude_still_moves_local_items_and_fails_plugins(self):
        self.seed()
        plan = self.plan()
        env = dict(self.env, WORKBENCH_CLAUDE_BIN=json.dumps([str(self.fake / "missing-bin")]))
        code, out = self.mb("apply-plan", data=plan, env=env)
        self.assertEqual(code, 1)
        self.assertTrue(any("claude" in f["reason"] for f in out["failed"]))
        self.assertTrue((self.root / "skills-off" / "pdf-maker").is_dir())

    def test_undo_plan_reverses_everything_and_pops(self):
        self.seed()
        self.mb("set-mode", "document")
        self.mb("apply-plan", data=self.plan())
        (self.root / "skills" / "lint-helper" / "notes.txt").write_text("mine", encoding="utf-8")  # manual edit survives
        code, out = self.mb("undo-plan")
        self.assertEqual((code, out["failed"]), (0, []), out)
        self.assertTrue(out["popped"])
        self.assertTrue((self.root / "skills" / "pdf-maker").is_dir())
        self.assertTrue((self.root / "skills-off" / "lint-helper" / "notes.txt").is_file())
        self.assertTrue((self.root / "agents" / "writer.md").is_file())
        self.assertTrue(self.state()["docs@mk"]["enabled"])
        self.assertFalse(self.state()["ts-lsp@mk"]["enabled"])
        self.assertEqual((self.root / "mode").read_text(encoding="utf-8").strip(), "document")
        self.assertEqual(self.mb("undo-plan")[1]["status"], "already undone")

    def test_undo_keeps_backup_when_something_fails(self):
        self.seed()
        self.mb("apply-plan", data=self.plan())
        self.item("pdf-maker", "squatter")  # the original place is taken again
        code, out = self.mb("undo-plan")
        self.assertEqual(code, 1)
        self.assertNotIn("popped", out)
        self.assertIsNotNone(self.mb("status")[1]["current"])

    def test_reset_exec_goes_back_to_baseline_and_stays_undoable(self):
        self.seed()
        self.mb("apply-plan", data=self.plan())
        code, out = self.mb("reset-exec")
        self.assertEqual((code, out["failed"]), (0, []), out)
        self.assertTrue((self.root / "skills" / "pdf-maker").is_dir())
        self.assertTrue((self.root / "skills-off" / "lint-helper").is_dir())
        self.assertFalse((self.root / "mode").exists())
        # v4.1: Default puts plugins back as they were before modes (docs was on, ts-lsp was off)
        self.assertTrue(self.state()["docs@mk"]["enabled"])
        self.assertFalse(self.state()["ts-lsp@mk"]["enabled"])
        self.assertEqual(self.mb("undo-plan")[0], 0)
        self.assertTrue(self.state()["ts-lsp@mk"]["enabled"])
        self.assertFalse(self.state()["docs@mk"]["enabled"])

    def test_reset_to_default_dry_run_success_and_undo(self):
        self.seed()
        self.mb("apply-plan", data=self.plan())
        self.assertEqual(self.mb("reset-to-default", "--dry-run")[0], 0)
        self.assertEqual((self.root / "mode").read_text(encoding="utf-8").strip(), "coding")
        code, out = self.mb("reset-to-default")
        self.assertEqual((code, out["mode"]), (0, "default"), out)
        self.assertEqual((self.root / "mode").read_text(encoding="utf-8").strip(), "default")
        self.assertTrue((self.root / "skills-off" / "pdf-maker").is_dir())  # v5.2: parked, back on the next mode
        older = self.mb("status")[1]["older"]
        self.assertEqual(self.mb("reset-to-default")[0], 0)
        self.assertEqual(self.mb("status")[1]["older"], older)  # a repeat records nothing
        self.assertEqual(self.mb("undo-plan")[0], 0)
        self.assertEqual((self.root / "mode").read_text(encoding="utf-8").strip(), "coding")

    def test_reset_to_default_failure_with_parked_items_is_default_not_the_old_mode(self):
        self.seed()
        self.mb("apply-plan", data=self.plan())
        (self.root / "mode-backup.history").mkdir(exist_ok=True)
        (self.root / "mode-backup.history" / "000009.json").write_text("{", encoding="utf-8")
        code, out = self.mb("reset-to-default")
        self.assertEqual(code, 1, out)
        self.assertEqual((self.root / "mode").read_text(encoding="utf-8").strip(), "default")
        self.assertIn("default-parked.json", {p.name for p in (self.root / "workbench-state").iterdir()})

    def test_reset_exec_orphans_only_with_flag_and_baseline_message(self):
        self.item("lonely", "x", folder="skills-off")
        code, out = self.mb("reset-exec")
        self.assertEqual(out["orphans"][0]["name"], "lonely")
        self.assertTrue(out.get("baseline"))
        self.assertTrue((self.root / "skills-off" / "lonely").is_dir())
        code, out = self.mb("reset-exec", "--include-orphans")
        self.assertEqual(code, 0, out)
        self.assertTrue((self.root / "skills" / "lonely").is_dir())

    def test_render_cards_maps_plan_to_items(self):
        self.seed()
        plan = self.plan()
        sibling = SCRIPT.parent / "catalog_render.py"
        stub = self.fake / "stub_dir"
        if sibling.exists():
            code, out = self.mb("render-cards", data=plan)
            self.assertEqual(code, 0, out)
            return
        stub.mkdir()
        copy = stub / "mode_backup.py"
        copy.write_bytes(SCRIPT.read_bytes())
        (stub / "catalog_render.py").write_text(
            "def render_cards(items, lang='en'):\n    return '|'.join(i['status']+':'+i['id'] for i in items)\n"
            "def render_html(items, lang='en'):\n    return '<html>%d</html>' % len(items)\n", encoding="utf-8")
        run = lambda *a, data=None: subprocess.run([sys.executable, str(copy), *a, "--claude-dir", str(self.root)],
                                                   input=json.dumps(data).encode(), capture_output=True, env=self.env)
        done = run("render-cards", "--html", str(self.fake / "out.html"), data=plan)
        out = json.loads(done.stdout.decode("utf-8"))
        self.assertEqual(done.returncode, 0, out)
        self.assertIn("disable:pdf-maker", out["cards"])
        self.assertIn("manual:xl@mk", out["cards"])
        self.assertEqual(out["html"], str(self.fake / "out.html"))
        self.assertTrue((self.fake / "out.html").read_text(encoding="utf-8").startswith("<html>"))

    def test_render_cards_without_module_is_a_clear_error(self):
        copy_dir = self.fake / "solo"
        copy_dir.mkdir()
        (copy_dir / "mode_backup.py").write_bytes(SCRIPT.read_bytes())
        done = subprocess.run([sys.executable, str(copy_dir / "mode_backup.py"), "render-cards", "--claude-dir", str(self.root)],
                              input=b"{}", capture_output=True, env=self.env)
        self.assertEqual(done.returncode, 2)
        self.assertIn("catalog_render", json.loads(done.stdout.decode("utf-8"))["error"])

    def load(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location("mode_backup_audit", SCRIPT)
        mod = importlib.util.module_from_spec(spec)
        sys.path.insert(0, str(SCRIPT.parent))
        self.addCleanup(sys.path.remove, str(SCRIPT.parent))
        spec.loader.exec_module(mod)
        return mod

    def test_failed_plugin_toggle_is_not_in_backup(self):
        self.item("pdf-maker", "Make PDF documents")
        self.plugins([{"id": "docs@mk", "scope": "user", "enabled": True, "description": "Word tools"}])
        (self.fake / "fail_always").write_text("1", encoding="utf-8")
        plan = {"mode": "coding", "auto_disable": [{"kind": "plugin", "id": "docs@mk"},
                                                    {"kind": "skill", "id": "pdf-maker"}]}
        code, out = self.mb("apply-plan", data=plan)
        self.assertEqual(code, 1, out)
        backup = self.mb("status")[1]["current"]
        self.assertEqual(backup["plugins"], [])
        self.assertEqual(len(backup["skillMoves"]), 1)

    def test_keyword_hits_need_a_trailing_boundary(self):
        mb = self.load()
        self.assertEqual(mb.hits("ui-slider", "slide"), 0)
        self.assertEqual(mb.hits("wordpress-sync", "word"), 0)
        self.assertEqual(mb.hits("testament-reader", "test"), 0)
        self.assertEqual(mb.hits("make slides", "slide"), 1)
        self.assertEqual(mb.hits("run tests", "test"), 1)
        self.assertEqual(mb.hits("엑셀 만들기", "엑셀"), 1)

    def test_stale_plan_is_refused(self):
        self.item("pdf-maker", "Make PDF documents")
        self.mb("set-mode", "document")
        plan = {"mode": "coding", "modeBefore": "research", "auto_disable": [{"kind": "skill", "id": "pdf-maker"}]}
        code, out = self.mb("apply-plan", data=plan)
        self.assertEqual(code, 2, out)
        self.assertIn("plan", out["error"])
        self.assertTrue((self.root / "skills" / "pdf-maker").is_dir())

    def test_double_apply_is_unchanged_not_conflict(self):
        self.item("pdf-maker", "Make PDF documents")
        plan = {"mode": "coding", "auto_disable": [{"kind": "skill", "id": "pdf-maker"}]}
        self.assertEqual(self.mb("apply-plan", data=plan)[0], 0)
        code, out = self.mb("apply-plan", data=plan)
        self.assertEqual((code, out["conflicts"], out["rejected"]), (0, [], []), out)
        self.assertEqual(out["unchanged_moves"], ["pdf-maker"])
        self.assertTrue((self.root / "skills-off" / "pdf-maker").is_dir())

    def test_folded_yaml_description_is_read(self):
        mb = self.load()
        path = self.root / "skills" / "folded"
        path.mkdir(parents=True)
        (path / "SKILL.md").write_text("---\nname: folded\ndescription: >\n  Make slides\n  for talks\n---\n", encoding="utf-8")
        store = mb.Store(self.root, False) if hasattr(mb, "Store") else None
        found = [i for i in mb.scan_local(store) if i["id"] == "folded"][0]
        self.assertEqual(found["description"], "Make slides for talks")
