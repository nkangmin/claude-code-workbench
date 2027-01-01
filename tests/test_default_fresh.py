"""Default parks everything the user added and the next mode brings it back. Temp folders and a stub claude CLI only."""
import contextlib
import io
import json
import os
import shutil
import subprocess
import sys
import unicodedata
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import doctor  # noqa: E402
import install  # noqa: E402
import test_mode_layers as layers  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
WB = "workbench@claude-code-workbench"
LINE = {"type": "command", "command": "my-line"}
MODE_SKILLS = ("mode-default", "기본", "mode-pick", "mode-reset", "coding", "코딩", "document", "문서", "data", "데이터",
               "research", "리서치", "design", "디자인")
PARKED = {"skills/plain-one", "skills/handoff", "skills/odd-thing", "agents/architect.md", "agents/reviewer.md",
          "commands/ship.md", "settings/statusLine", "settings/autoCompactWindow"}


class DefaultFresh(unittest.TestCase):
    write_json, skill = staticmethod(layers.Layers.write_json), staticmethod(layers.Layers.skill)
    mb, servers, plugins, calls = (layers.Layers.mb, layers.Layers.servers, layers.Layers.plugins, layers.Layers.calls)
    plan, apply = layers.Layers.plan, layers.Layers.apply

    def setUp(self):
        layers.Layers.setUp(self)
        self.write_json(self.fake / "plugins.json", [
            {"id": "workbench@claude-code-workbench", "scope": "user", "enabled": True}])
        (self.root / "skills" / "pdf-maker").rename(self.root / "skills" / "plain-one")  # no mode turns this one off
        for name in MODE_SKILLS + ("plain-one", "handoff", "odd-thing", "synced", ".hidden"):
            self.skill(self.root / "skills" / name, "code helper")  # coding calls for it, so a switch keeps it on
        for name in ("agents/architect.md", "agents/reviewer.md", "commands/ship.md", "CLAUDE.md"):
            self.put(name, "mine: " + name)
        self.write_json(self.root / "workbench-manifest.json", {"files": {"skills/handoff/SKILL.md": "x"}})
        self.start = {"theme": "dark", "statusLine": LINE, "permissions": {"deny": ["Read(**/.env)"]},
                      "autoCompactWindow": 200000, "env": {"A": "가"}}
        self.write_json(self.root / "settings.json", self.start)
        self.before = self.tree()

    def put(self, name, text):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def read(self, name):
        return (self.root / name).read_text(encoding="utf-8")

    def settings(self):
        return json.loads(self.read("settings.json"))

    def record(self):
        return json.loads(self.read("workbench-state/default-parked.json"))["items"]

    def tree(self):
        """Every user file with its content; the engine's own state is left out."""
        out = {}
        for path in self.root.rglob("*"):
            name = path.relative_to(self.root).as_posix()
            if path.is_file() and not name.startswith(("workbench-state/", "mode", "settings.json")):
                out[name] = path.read_bytes()
        return out

    def default(self, code=0):
        got, out = self.mb("reset-to-default")
        self.assertEqual(got, code, out)
        return out

    def assert_restored(self):
        self.assertEqual(self.tree(), self.before)
        self.assertEqual(self.settings(), self.start)
        self.assertEqual(self.record(), {})

    def test_dry_run_lists_every_item_and_writes_nothing(self):
        code, out = self.mb("reset-to-default", "--dry-run")
        self.assertEqual((code, set(out["wouldPark"])), (0, PARKED), out)
        self.assertEqual((self.tree(), self.settings()), (self.before, self.start))
        self.assertFalse((self.root / "workbench-state").exists())

    def test_default_parks_and_undo_restores(self):
        out = self.default()
        self.assertEqual((set(out["parked"]), out["conflicts"], out["verify"]["ok"]), (PARKED, [], True), out)
        self.assertEqual({p.name for p in (self.root / "skills").iterdir()}, set(MODE_SKILLS) | {"synced", ".hidden"})
        for name in ("agents-off/reviewer.md", "commands-off/ship.md", "CLAUDE.md", "skills-off/handoff/SKILL.md"):
            self.assertTrue((self.root / name).is_file(), name)
        self.assertEqual(self.settings(), {k: v for k, v in self.start.items() if k not in ("statusLine", "autoCompactWindow")})
        self.assertEqual(self.servers(), {"mine": self.mine})
        self.assertEqual(self.mb("verify")[0], 0)
        self.assertTrue(self.mb("reset-to-default")[1].get("baseline"))
        self.assertEqual(self.mb("reset-to-default")[1]["orphans"], [])
        code, out = self.mb("undo-plan")
        self.assertEqual((code, out["failed"], out["conflicts"], out["verify"]["ok"]), (0, [], [], True), out)
        self.assert_restored()

    def test_the_next_mode_restores_then_applies_its_own_moves(self):
        self.default()
        parked = self.tree()
        plan, code, out = self.apply("document", extra=False)
        self.assertEqual((code, out["failed"], out["conflicts"], out["verify"]["ok"]), (0, [], [], True), out)
        self.assertEqual(set(out["restored"]), PARKED)
        self.assertIn("agents/reviewer.md", {e["kind"] + "s/" + e["id"] + ".md" for e in plan["restore"]})
        self.assertEqual(self.mb("render-cards", "--plan", plan["planFile"])[0], 0)
        self.assertTrue((self.root / "agents-off" / "architect.md").is_file())  # the document mode's own policy
        self.assertEqual((self.record(), self.settings()), ({}, self.start))
        self.assertEqual(self.read("CLAUDE.md"), "mine: CLAUDE.md")
        # Default again adopts the agent the mode turned off, so the next mode still gets it back
        out = self.default()
        self.assertTrue(out["verify"]["ok"], out)
        self.assertEqual((set(self.record()), self.tree()), (PARKED, parked))
        self.assertEqual(self.mb("undo-plan")[0], 0)
        self.assertTrue((self.root / "agents-off" / "architect.md").is_file())
        self.assertEqual(self.record(), {})
        code, out = self.mb("undo-plan")  # undo of the switch goes back to Default
        self.assertEqual((code, out["failed"], out["verify"]["ok"]), (0, [], True), out)
        self.assertEqual((set(self.record()), self.tree()), (PARKED, parked))
        self.assertEqual(self.apply("coding", extra=False)[1], 0)
        self.assertTrue((self.root / "agents" / "architect.md").is_file())
        self.assertEqual(self.record(), {})

    def test_taken_names_are_conflicts_and_nothing_is_overwritten(self):
        self.default()
        self.put("commands/ship.md", "newer")
        self.put("agents/reviewer.md", "newer")
        out = self.default(code=1)  # a second Default keeps the first record and both copies
        self.assertEqual({c["name"] for c in out["conflicts"]}, {"commands/ship.md", "agents/reviewer.md"}, out)
        self.assertEqual((out["verify"]["ok"], self.mb("verify")[0]), (False, 1))
        self.assertEqual(set(self.record()), PARKED)
        out = self.apply("coding", extra=False)[2]
        self.assertEqual({c["name"] for c in out["conflicts"]}, {"commands/ship.md", "agents/reviewer.md"}, out)
        self.assertFalse(out["verify"]["ok"])
        self.assertEqual(set(self.record()), {"commands/ship.md", "agents/reviewer.md"})
        for on, off in (("commands/ship.md", "commands-off/ship.md"), ("agents/reviewer.md", "agents-off/reviewer.md")):
            self.assertEqual((self.read(on), self.read(off)), ("newer", "mine: " + on))
        for name in ("commands/ship.md", "agents/reviewer.md"):
            (self.root / name).unlink()
        self.assertEqual(self.apply("coding", extra=False)[2]["conflicts"], [])  # the kept record finishes the restore
        self.assert_restored()

    def test_global_claude_md_stays_and_an_older_parked_one_comes_back(self):
        self.default()
        self.assertEqual(self.read("CLAUDE.md"), "mine: CLAUDE.md")
        self.assertFalse((self.root / "CLAUDE.md.off").exists())
        (self.root / "CLAUDE.md").rename(self.root / "CLAUDE.md.off")  # as a Default before 4.3.4 left it
        record = dict(self.record(), **{"CLAUDE.md": {}})
        self.write_json(self.root / "workbench-state" / "default-parked.json", {"version": 1, "items": record})
        self.assertEqual(self.apply("coding", extra=False)[1], 0)
        self.assertEqual(self.read("CLAUDE.md"), "mine: CLAUDE.md")

    def test_an_unrelated_off_file_is_never_taken_over(self):
        self.put("commands-off/ship.md", "older")
        out = self.default(code=1)
        self.assertEqual([c["name"] for c in out["conflicts"]], ["commands/ship.md"], out)
        self.assertNotIn("commands/ship.md", self.record())
        self.assertEqual((self.read("commands/ship.md"), self.read("commands-off/ship.md")), ("mine: commands/ship.md", "older"))
        self.assertEqual(self.read("mode"), "default\n")

    def test_a_setting_changed_after_default_is_kept(self):
        self.default()
        self.write_json(self.root / "settings.json", dict(self.settings(), statusLine={"command": "new"}))
        code, out = self.apply("coding", extra=False)[1:]
        self.assertEqual(self.settings(), dict(self.start, statusLine={"command": "new"}))
        self.assertEqual((code, [c["name"] for c in out["conflicts"]]), (1, ["settings/statusLine"]), out)
        self.assertEqual((self.record(), self.mb("verify")[0]), ({"settings/statusLine": {"value": LINE}}, 1))
        settings = self.settings()
        del settings["statusLine"]
        self.write_json(self.root / "settings.json", settings)
        self.assertEqual(self.apply("coding", extra=False)[1], 0)  # the original value was still restorable
        self.assert_restored()

    def test_a_second_default_keeps_the_first_setting_on_record(self):
        self.default()
        self.write_json(self.root / "settings.json", dict(self.settings(), statusLine={"command": "new"}))
        self.default()
        self.assertEqual(self.record()["settings/statusLine"], {"value": LINE, "later": [{"command": "new"}]})
        self.assertNotIn("statusLine", self.settings())
        self.assertEqual(self.mb("undo-plan")[0], 0)  # undo of the second one gives back what it took
        self.assertEqual((self.settings()["statusLine"], self.record()["settings/statusLine"]), ({"command": "new"}, {"value": LINE}))
        self.default()
        self.assertEqual(self.apply("coding", extra=False)[1], 0)
        self.assert_restored()

    def test_an_item_at_neither_place_keeps_its_record_and_fails(self):
        self.default()
        (self.root / "agents-off" / "reviewer.md").rename(self.root / "elsewhere.md")
        for _ in range(2):
            code, out = self.apply("coding", extra=False)[1:]
            self.assertEqual((code, [c["name"] for c in out["conflicts"]]), (1, ["agents/reviewer.md"]), out)
            self.assertEqual((set(self.record()), self.mb("verify")[0]), ({"agents/reviewer.md"}, 1))

    def test_a_failed_move_is_reported_and_retried(self):
        rename = os.rename

        def locked(source, target):
            if Path(source).name in ("odd-thing", "ship.md"):
                raise PermissionError("in use")
            rename(source, target)
        os.rename = locked
        try:
            out = self.default(code=1)
        finally:
            os.rename = rename
        self.assertEqual({f["name"] for f in out["failed"]}, {"skills/odd-thing", "commands/ship.md"}, out)
        self.assertTrue({"skills/odd-thing is still on", "commands/ship.md is still on"} <= set(out["verify"]["problems"]))
        self.assertEqual(self.mb("verify")[0], 1)
        self.default()
        self.assertEqual(set(self.record()), PARKED)
        self.assertEqual(self.apply("coding", extra=False)[1], 0)
        self.assert_restored()

    def test_unreadable_files_stop_the_parking_instead_of_losing_anything(self):
        self.put("settings.json", "{broken")
        self.assertIn("settings.json", {f["name"] for f in self.default(code=1)["failed"]})
        self.assertEqual(self.read("settings.json"), "{broken")
        self.put("workbench-state/default-parked.json", "{broken")
        self.put("agents/new.md", "x")
        out = self.default(code=1)
        self.assertIn("default-parked.json", {f["name"] for f in out["failed"]})
        self.assertFalse(out["verify"]["ok"] if "verify" in out else self.mb("verify")[1]["ok"])
        self.assertTrue((self.root / "agents" / "new.md").is_file())
        self.assertEqual(self.read("workbench-state/default-parked.json"), "{broken")

    def test_a_forged_record_moves_nothing_outside_the_known_places(self):
        self.put("workbench-state/x.off", "secret")
        self.write_json(self.root / "workbench-state" / "default-parked.json", {"version": 1, "items": {
            "skills/../workbench-state": {}, "skills/..": {}, "hooks/a.md": {}, "settings/hooks": {"value": 1}}})
        out = self.apply("coding", extra=False)[2]
        self.assertEqual(len(out["failed"]), 4, out)
        self.assertEqual((self.tree(), self.settings()), (self.before, self.start))

    def test_without_the_claude_cli_the_mode_is_default_and_the_next_switch_restores(self):
        self.env["WORKBENCH_CLAUDE_BIN"] = "none-such"
        out = self.default(code=1)
        self.assertEqual([f["name"] for f in out["failed"]], ["plugins"], out)
        self.assertEqual((self.read("mode"), out["mode"]), ("default\n", "default"))  # items are parked
        self.assertEqual(set(self.record()), PARKED)
        self.assertEqual(self.apply("coding", extra=False)[1], 0)
        self.assert_restored()

    def test_mode_reset_after_default_brings_everything_back(self):
        self.default()
        code, out = self.mb("reset-exec")
        self.assertEqual((code, set(out["restored"])), (0, PARKED), out)
        self.assert_restored()

    def test_doctor_does_not_warn_about_parked_items(self):
        self.default()
        report = doctor.Report()
        doctor.check_modes(report, self.root)
        self.assertEqual([r for r in report if r["level"] != "PASS"], [])
        self.put("workbench-state/default-parked.json", "{broken")
        report = doctor.Report()
        doctor.check_modes(report, self.root)
        self.assertIn("default-parked.json is broken", json.dumps(report))
        (self.root / "workbench-state" / "default-parked.json").unlink()
        self.put("commands-off/lost.md", "x")
        report = doctor.Report()
        doctor.check_modes(report, self.root)
        self.assertIn("commands-off/ has", json.dumps(report))

    def set_plugins(self, **on):
        self.write_json(self.fake / "plugins.json", [{"id": WB, "scope": "user", "enabled": True}] + [
            {"id": n + "@mk", "scope": "user", "enabled": v} for n, v in on.items()])

    def test_plugins_default_turned_off_come_back_with_the_next_mode(self):
        self.set_plugins(mine=True, idle=False)
        out = self.default()
        self.assertEqual(self.plugins(), {WB: True, "mine@mk": False, "idle@mk": False}, out)
        self.assertEqual(set(self.record()), PARKED | {"plugins/mine@mk"})
        plan, code, out = self.apply("coding", extra=False)
        self.assertIn("mine@mk", {e["id"] for e in plan["restore"]})
        self.assertEqual((code, out["verify"]["ok"]), (0, True), out)
        self.assertEqual(self.plugins(), {WB: True, "mine@mk": True, "idle@mk": False})
        managed = json.loads(self.read("workbench-state/managed.json"))["plugins"]
        self.assertTrue(managed["mine@mk"]["enabledBefore"])  # never "mode-owned, off"
        self.assert_restored()
        self.assertEqual(self.mb("undo-plan")[0], 0)  # back to Default
        self.assertEqual((self.plugins()["mine@mk"], "plugins/mine@mk" in self.record()), (False, True))
        self.assertEqual(self.mb("undo-plan")[0], 0)  # back to before Default
        self.assertEqual((self.plugins()["mine@mk"], self.record()), (True, {}))
        self.default()
        self.assertEqual(self.mb("reset-exec")[0], 0)
        self.assertEqual((self.plugins()["mine@mk"], self.record()), (True, {}))

    def test_a_plugin_the_user_turned_on_after_default_stays_on(self):
        self.set_plugins(mine=True)
        self.default()
        self.set_plugins(mine=True)
        code, out = self.apply("coding", extra=False)[1:]
        self.assertEqual((code, out["verify"]["ok"], self.record()), (0, True, {}), out)
        self.assertTrue(self.plugins()["mine@mk"])

    def test_a_plugin_that_cannot_be_turned_on_keeps_its_record(self):
        self.set_plugins(mine=True)
        self.default()
        (self.fake / "fail_plugin").touch()
        code, out = self.apply("coding", extra=False)[1:]
        self.assertEqual((code, out["verify"]["ok"], set(self.record())), (1, False, {"plugins/mine@mk"}), out)
        (self.fake / "fail_plugin").unlink()
        self.assertEqual(self.apply("coding", extra=False)[1], 0)
        self.assertEqual((self.plugins()["mine@mk"], self.record()), (True, {}))

    def test_user_mcp_servers_stay_and_are_manual_without_their_config(self):
        for out in (self.mb("reset-to-default", "--dry-run")[1], self.default(), self.mb("verify")[1]):
            self.assertIn("mine", [m["id"] for m in out["manual_only"] if m["kind"] == "mcp"], out)
            self.assertNotIn("mine-key", json.dumps(out))
        self.assertEqual(self.servers(), {"mine": self.mine})
        for path in self.root.rglob("*.json"):
            if path.name != ".claude.json":
                self.assertNotIn("mine-key", path.read_text(encoding="utf-8"), path)

    def test_a_short_lock_is_retried(self):
        rename, busy = os.rename, {"odd-thing": 2}

        def locked(source, target):
            if busy.get(Path(source).name):
                busy[Path(source).name] -= 1
                raise PermissionError("in use")
            rename(source, target)
        with mock.patch.object(os, "rename", locked):
            self.assertEqual(self.default()["failed"], [])
        self.assertEqual((busy["odd-thing"], set(self.record())), (0, PARKED))

    def test_a_partial_failure_in_a_work_mode_does_not_write_that_mode_back(self):
        self.put("mode", "coding\n")
        self.env["WORKBENCH_CLAUDE_BIN"] = "none-such"
        self.default(code=1)
        self.assertEqual(self.read("mode"), "default\n")

    def test_a_failure_with_nothing_parked_keeps_the_mode(self):
        for name in ("skills", "agents", "commands"):
            shutil.rmtree(self.root / name)
        for name in ("CLAUDE.md", "settings.json"):
            (self.root / name).unlink()
        self.put("mode", "coding\n")
        self.env["WORKBENCH_CLAUDE_BIN"] = "none-such"
        self.default(code=1)
        self.assertEqual(self.read("mode"), "coding\n")

    def test_an_unreadable_record_never_brings_the_old_mode_name_back(self):
        self.put("mode", "coding\n")
        self.put("workbench-state/default-parked.json", "{broken")
        self.default(code=1)
        self.assertEqual(self.read("mode"), "default\n")

    def test_a_linked_agents_folder_is_skipped_and_reported(self):
        real = self.root.parent / "real-agents"
        (self.root / "agents").rename(real)
        try:
            if os.name == "nt":
                import _winapi
                _winapi.CreateJunction(str(real), str(self.root / "agents"))
            else:
                os.symlink(real, self.root / "agents")
        except OSError:
            self.skipTest("no links here")
        out = self.default(code=1)
        self.assertEqual({c["name"] for c in out["conflicts"]}, {"agents/architect.md", "agents/reviewer.md"}, out)
        self.assertEqual({p.name for p in real.iterdir()}, {"architect.md", "reviewer.md"})
        self.assertFalse(out["verify"]["ok"])
        self.assertFalse(any(n.startswith("agents/") for n in self.record()))

    def test_decomposed_korean_names_are_still_the_mode_skills(self):
        for name in ("기본", "코딩"):
            (self.root / "skills" / name).rename(self.root / "skills" / unicodedata.normalize("NFD", name))
        self.assertEqual(set(self.default()["parked"]), PARKED)
        self.assertTrue((self.root / "skills" / unicodedata.normalize("NFD", "기본")).is_dir())

    def test_a_repeated_default_that_changes_nothing_adds_no_backup(self):
        self.default()
        self.put("commands/ship.md", "newer")
        backups = lambda: [(p.name, p.read_bytes()) for p in [self.root / "mode-backup.json",
                                                              *sorted((self.root / "mode-backup.history").glob("*.json"))]]
        first = backups()
        for _ in range(2):
            self.assertEqual([c["name"] for c in self.default(code=1)["conflicts"]], ["commands/ship.md"])
            self.assertEqual(backups(), first)
        (self.root / "commands/ship.md").unlink()
        self.assertTrue(self.default()["baseline"])
        self.assertEqual(backups(), first)

    # -- the hooks and the installer while Default is on
    def hook(self, name, **data):
        env = dict(self.env, WORKBENCH_STATE_DIR=str(self.root.parent / "state"), HOME=str(self.root.parent),
                   USERPROFILE=str(self.root.parent), PYTHONUTF8="1")
        for key in ("CLAUDE_PROJECT_DIR", "WORKBENCH_DISABLED_HOOKS", "WORKBENCH_FORCE_RULES", "WORKBENCH_COACH"):
            env.pop(key, None)
        done = subprocess.run([sys.executable, str(ROOT / "setup" / "hooks" / ("workbench_%s.py" % name))], env=env, timeout=60,
                              input=json.dumps(dict({"session_id": "s1", "cwd": str(self.project)}, **data)).encode("utf-8"),
                              capture_output=True, cwd=str(self.project))
        self.assertEqual(done.returncode, 0, done.stderr)
        return done.stdout.decode("utf-8")

    def test_hooks_give_no_rules_or_advice_in_default_only(self):
        log = self.project / "log.jsonl"
        log.write_text(json.dumps({"message": {"usage": {"input_tokens": 260000}}}) + "\n" + "".join(
            json.dumps(line) + "\n" for n in range(2) for line in (
                {"type": "assistant", "message": {"content": [{"type": "tool_use", "name": "Bash", "id": "b%d" % n, "input": {"command": "x"}}]}},
                {"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": "b%d" % n, "is_error": True, "content": "bad"}]}})),
            encoding="utf-8")
        ask = "implement payment for the shop"
        calls = (("session", {}), ("router", {"prompt": ask}), ("context", {"prompt": "go on", "transcript_path": str(log)}),
                 ("nudge", {"transcript_path": str(log), "error": "bad", "tool_input": {"command": "y"}}))
        (self.root / "CLAUDE.md").unlink()
        for name, data in calls:  # no mode was ever chosen: as before
            self.assertTrue(self.hook(name, session_id="before", **data), name)
        self.put("mode", "default\n")
        for name, data in calls:
            self.assertEqual(self.hook(name, session_id="after", **data), "", name)

    def test_the_risk_stop_stays_in_default_without_naming_a_parked_agent(self):
        edit = {"tool_name": "Edit", "tool_input": {"file_path": str(self.project / "auth" / "login.py")}}
        self.assertIn("chief-orchestrator", self.hook("orchestrate_guard", session_id="a", **edit))
        self.default()
        out = self.hook("orchestrate_guard", session_id="b", **edit)
        self.assertIn('"deny"', out)
        self.assertIn("PLAN.md", out)
        for word in ("orchestrat", "architect", "scout"):
            self.assertNotIn(word, out)

    def install(self, *args):
        with contextlib.redirect_stdout(io.StringIO()) as out:
            code = install.main([*args, "--claude-dir", str(self.root)])
        return code, out.getvalue()

    def test_install_accepts_parked_items_and_does_not_recreate_them(self):
        for name in ("agents/architect.md", "agents/reviewer.md", "skills/handoff/SKILL.md", "workbench-manifest.json"):
            (self.root / name).unlink()
        for name in MODE_SKILLS:
            (self.root / "skills" / name / "SKILL.md").unlink()
        self.assertEqual(self.install("--apply", "--agents", "--modes")[0], 0)
        self.assertEqual(self.install("--check")[0], 0)
        self.default()
        before = self.tree(), self.settings()
        code, text = self.install("--check")
        self.assertEqual((code, "missing" in text), (0, False), text)
        code, text = self.install("--apply")
        self.assertIn("nothing to change", text)
        self.assertEqual((code, (self.tree(), self.settings())), (0, before))
        self.assertTrue((self.root / "CLAUDE.md").is_file())  # Default never sets the global instructions aside
        for name in ("agents/reviewer.md", "skills/handoff"):
            self.assertFalse((self.root / name).exists(), name)
        self.assertNotIn("autoCompactWindow", self.settings())
        self.assertEqual(self.apply("coding", extra=False)[1], 0)
        self.assertEqual(self.install("--check")[0], 0)
        self.default()
        self.assertEqual(self.install("--uninstall")[0], 0)
        self.assertEqual(self.read("commands-off/ship.md"), "mine: commands/ship.md")
        self.assertFalse((self.root / "agents-off" / "reviewer.md").exists())
        self.assertNotIn("agents/reviewer.md", self.record())
        self.assertIn("commands/ship.md", self.record())

    def test_install_stops_on_a_broken_record(self):
        self.put("workbench-state/default-parked.json", "{broken")
        with self.assertRaises(SystemExit):
            self.install("--apply")
        self.assertEqual((self.tree(), self.settings()), (self.before, self.start))


if __name__ == "__main__":
    unittest.main()
