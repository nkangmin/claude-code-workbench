"""Default uninstalls the plugins a mode itself installed, and nothing else. Stub claude CLI and temp folders only."""
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_mode_layers as layers  # noqa: E402

PID = "figma@claude-plugins-official"
MINE = "mine@claude-plugins-official"
FAKE = layers.FAKE_CLAUDE.replace("item = next(", r'''
if sub == "uninstall" and os.path.exists(os.path.join(home, "fail_uninstall")):
    sys.exit(1)
if sub == "uninstall":
    if "--keep-data" not in args or args[args.index("--scope") + 1] != "user":
        sys.exit(1)
    state = [p for p in state if not (p["id"] == pid and p["scope"] == "user")]
if sub == "install" and os.path.exists(os.path.join(home, "fail_install")):
    sys.exit(1)
if sub == "install" and not any(p["id"] == pid and p["scope"] == "user" for p in state):
    state.insert(0, {"id": pid, "scope": "user", "enabled": True})
    record = os.path.join(os.environ["CLAUDE_CONFIG_DIR"], "plugins", "installed_plugins.json")
    data = json.load(open(record)) if os.path.exists(record) else {"version": 2, "plugins": {}}
    count = len(open(os.path.join(home, "calls.log")).readlines())
    data["plugins"][pid] = [{"scope": "user", "installedAt": "call-%d" % count}]
    json.dump(data, open(record, "w"))
item = next(''', 1)


class DefaultUninstall(unittest.TestCase):
    write_json, skill = staticmethod(layers.Layers.write_json), staticmethod(layers.Layers.skill)
    mb, servers, plugins, calls = (layers.Layers.mb, layers.Layers.servers, layers.Layers.plugins, layers.Layers.calls)
    plan, apply = layers.Layers.plan, layers.Layers.apply

    def setUp(self):
        layers.Layers.setUp(self)
        (self.fake / "claude.py").write_text(FAKE, encoding="utf-8")
        self.write_json(self.root / "plugins" / "known_marketplaces.json",
                        {"claude-plugins-official": {"source": {"source": "github", "repo": "anthropics/claude-plugins-official"}}})
        self.write_json(self.fake / "plugins.json", [
            {"id": MINE, "scope": "user", "enabled": False, "description": "installed and turned off by the user"},
            {"id": "slides@synced", "scope": "synced", "enabled": True},
            {"id": "agents-md@builtin", "scope": "user", "enabled": True},
            {"id": "bar@inline", "scope": "session", "enabled": True},
            {"id": "workbench@claude-code-workbench", "scope": "user", "enabled": True}])
        self.write_json(self.extra, {"install": [{"id": PID, "official": True}, {"id": MINE, "official": True}],
                                     "mcp": [{"name": "gh", "config": self.gh}],
                                     "skills": [{"name": "sql-helper", "source": str(self.source)}]})

    def managed(self):
        return json.loads((self.root / "workbench-state" / "managed.json").read_text(encoding="utf-8"))

    def set_plugin(self, pid, enabled):
        data = json.loads((self.fake / "plugins.json").read_text(encoding="utf-8"))
        for item in data:
            if item["id"] == pid:
                item["enabled"] = enabled
        self.write_json(self.fake / "plugins.json", data)

    def stamp(self, value=None):
        path = self.root / "plugins" / "installed_plugins.json"
        data = json.loads(path.read_text(encoding="utf-8"))
        if value:  # as if the user removed the plugin and installed it again
            data["plugins"][PID][0]["installedAt"] = value
            self.write_json(path, data)
        return data["plugins"][PID][0]["installedAt"]

    def listing(self, change):
        path = self.fake / "plugins.json"
        self.write_json(path, change(json.loads(path.read_text(encoding="utf-8"))))

    def uninstalls(self):
        return [c["args"] for c in self.calls() if c["args"][:2] == ["plugin", "uninstall"]]

    def switch(self):
        code, out = self.apply()[1:]
        self.assertEqual((code, out["failed"]), (0, []), out)
        self.assertTrue(self.plugins()[PID])

    def test_only_the_installed_plugin_is_marked_and_uninstalled(self):
        self.switch()
        records = self.managed()["plugins"]
        self.assertEqual(records[PID], {"enabledBefore": False, "installedByMode": True, "installedAt": self.stamp()})
        self.assertEqual(records[MINE], {"enabledBefore": False})  # the pick only turned it on
        code, dry = self.mb("reset-to-default", "--dry-run")
        self.assertIn(["uninstall", PID, "--scope", "user", "--keep-data"], dry["wouldRun"])
        self.assertIn(PID, self.plugins())
        code, out = self.mb("reset-to-default")
        self.assertEqual((code, out["failed"]), (0, []), out)
        self.assertTrue(out["verify"]["ok"], out["verify"])
        self.assertEqual(self.uninstalls(), [["plugin", "uninstall", PID, "--scope", "user", "--keep-data", "--json"]])
        self.assertEqual(self.plugins(), {MINE: False, "slides@synced": False, "agents-md@builtin": True,
                                          "bar@inline": True, "workbench@claude-code-workbench": True})
        self.assertNotIn(PID, self.managed()["plugins"])
        self.assertEqual(self.mb("verify")[0], 0)
        self.assertTrue(self.mb("reset-to-default")[1].get("baseline"))

    def test_undo_installs_again_and_the_next_default_removes_again(self):
        for enabled in (True, False):  # a disabled one is uninstalled too, and comes back disabled
            with self.subTest(enabled=enabled):
                self.switch()
                self.set_plugin(PID, enabled)
                self.assertEqual(self.mb("reset-to-default")[0], 0)
                self.assertNotIn(PID, self.plugins())
                self.assertIn(["install", PID, "--scope", "user"], self.mb("undo-plan", "--dry-run")[1]["wouldRun"])
                code, out = self.mb("undo-plan")
                self.assertEqual((code, out["failed"], out["verify"]["ok"]), (0, [], True), out)
                self.assertEqual(self.plugins()[PID], enabled)
                self.assertTrue(self.managed()["plugins"][PID]["installedByMode"])
                self.assertEqual(self.mb("reset-to-default")[0], 0)
                self.assertNotIn(PID, self.plugins())

    def test_failed_uninstall_keeps_the_record_and_verify_says_so(self):
        self.switch()
        (self.fake / "fail_uninstall").write_text("x", encoding="utf-8")
        code, out = self.mb("reset-to-default")
        self.assertEqual((code, [f["id"] for f in out["failed"]]), (1, [PID]), out)
        self.assertTrue(self.managed()["plugins"][PID]["installedByMode"])
        problem = "plugin %s is still installed" % PID
        self.assertIn(problem, out["verify"]["problems"])
        code, ver = self.mb("verify")
        self.assertEqual((code, ver["ok"]), (1, False))
        self.assertIn(problem, ver["problems"])
        (self.fake / "fail_uninstall").unlink()
        self.assertEqual(self.mb("reset-to-default")[0], 0)
        self.assertNotIn(PID, self.plugins())
        self.assertEqual(self.mb("verify")[0], 0)

    def skill_dirs(self):
        return [f for f in ("skills", "skills-off") if (self.root / f / "sql-helper").is_dir()]

    def test_default_deletes_the_added_skill_and_undo_copies_it_back(self):
        self.switch()
        code, out = self.mb("reset-to-default")
        self.assertEqual((code, self.skill_dirs(), out["verify"]["ok"]), (0, [], True), out)
        self.assertNotIn("sql-helper", self.managed()["skills"])
        code, out = self.mb("undo-plan")
        self.assertEqual((code, self.skill_dirs()), (0, ["skills"]), out)
        self.assertIn("sql-helper", self.managed()["skills"])

    def test_default_deletes_a_copy_already_parked_by_another_mode(self):
        self.switch()
        self.write_json(self.extra, {"mcp": [], "skills": []})
        self.apply("document", extra=False)
        self.assertEqual(self.skill_dirs(), ["skills-off"])
        code, out = self.mb("reset-to-default")
        self.assertEqual((code, self.skill_dirs()), (0, []), out)
        code, out = self.mb("undo-plan")
        self.assertEqual((code, self.skill_dirs()), (0, ["skills-off"]), out)

    def test_default_parks_the_skill_when_its_source_is_gone(self):
        self.switch()
        (self.source / "SKILL.md").unlink()
        code, out = self.mb("reset-to-default")
        self.assertEqual((code, self.skill_dirs()), (0, ["skills-off"]), out)

    def test_default_keeps_an_mcp_server_the_user_replaced(self):
        self.switch()
        path = self.root / ".claude.json"
        data = json.loads(path.read_text(encoding="utf-8"))
        data["mcpServers"]["gh"] = self.mine
        self.write_json(path, data)
        code, out = self.mb("reset-to-default")
        self.assertEqual((code, out["verify"]["ok"]), (0, True), out)
        self.assertEqual(self.servers()["gh"], self.mine)
        self.assertIn("gh", [m["id"] for m in out["manual_only"]])

    def test_default_keeps_a_skill_the_user_edited(self):
        self.switch()
        (self.root / "skills" / "sql-helper" / "notes.md").write_text("mine", encoding="utf-8")
        code, out = self.mb("reset-to-default")
        self.assertEqual((code, self.skill_dirs()), (0, ["skills-off"]), out)
        self.assertIn("sql-helper", [m["id"] for m in out["manual_only"]])

    def test_verify_reports_leftover_mcp_server_and_skill(self):
        self.switch()
        self.mb("reset-to-default")
        managed = self.managed()
        managed["mcp"]["gh"] = {"modes": ["coding"]}
        self.write_json(self.root / "workbench-state" / "managed.json", managed)
        self.write_json(self.root / ".claude.json", {"mcpServers": {"mine": self.mine, "gh": self.gh}})
        managed["skills"]["sql-helper"] = {"modes": ["coding"]}
        self.write_json(self.root / "workbench-state" / "managed.json", managed)
        self.skill(self.root / "skills" / "sql-helper", "back again")
        code, ver = self.mb("verify")
        self.assertEqual((code, ver["ok"]), (1, False))
        self.assertEqual(sorted(ver["problems"]), ["MCP server gh is still there", "external skill sql-helper is still on"])

    def test_excluded_ids_survive_even_when_marked(self):
        before = self.plugins()
        marked = [i for i in before if i != MINE] + ["workbench@claude-plugins-official"]
        self.write_json(self.root / "workbench-state" / "managed.json", {
            "plugins": dict({i: {"enabledBefore": True, "installedByMode": True, "installedAt": "t"} for i in marked},
                            **{MINE: {"enabledBefore": False}})})
        self.write_json(self.root / "plugins" / "installed_plugins.json", {
            "plugins": {i: [{"scope": "user", "installedAt": "t"}] for i in marked + [MINE]}})
        self.assertEqual(self.mb("reset-to-default")[0], 0)
        self.assertEqual(self.uninstalls(), [])
        self.assertEqual(self.plugins(), dict(before, **{"slides@synced": False}))

    def test_a_plugin_removed_by_hand_loses_its_mark(self):
        self.switch()
        data = json.loads((self.fake / "plugins.json").read_text(encoding="utf-8"))
        self.write_json(self.fake / "plugins.json", [p for p in data if p["id"] != PID])
        self.assertEqual(self.mb("reset-to-default")[0], 0)
        self.assertEqual(self.uninstalls(), [])
        self.assertNotIn(PID, self.managed()["plugins"])

    def test_a_project_only_listing_drops_the_mark(self):
        self.switch()
        self.listing(lambda items: [dict(p, scope="project") if p["id"] == PID else p for p in items])
        self.mb("reset-to-default")
        self.assertEqual(self.uninstalls(), [])
        self.assertNotIn(PID, self.managed()["plugins"])

    def test_undo_restores_the_user_copy_beside_a_project_copy(self):
        self.switch()
        self.listing(lambda items: items + [{"id": PID, "scope": "project", "enabled": True}])
        self.mb("reset-to-default")
        scopes = lambda: sorted(p["scope"] for p in json.loads(
            (self.fake / "plugins.json").read_text(encoding="utf-8")) if p["id"] == PID)
        self.assertEqual(scopes(), ["project"])
        (self.fake / "fail_install").write_text("x", encoding="utf-8")
        code, out = self.mb("undo-plan")
        self.assertEqual((code, [f["id"] for f in out["failed"]]), (1, [PID]), out)
        self.assertNotIn("popped", out)
        kept = {e["id"]: e for e in self.mb("status")[1]["current"]["plugins"]}
        self.assertTrue(kept[PID]["managed"]["installedByMode"])
        (self.fake / "fail_install").unlink()
        code, out = self.mb("undo-plan")
        self.assertEqual((code, out["failed"], out.get("popped")), (0, [], True), out)
        self.assertEqual(scopes(), ["project", "user"])
        self.assertEqual(self.managed()["plugins"][PID]["installedAt"], self.stamp())

    def test_a_reinstall_by_the_user_is_only_turned_off(self):
        for how in ("mismatch", "unreadable"):
            with self.subTest(how=how):
                self.switch()
                if how == "mismatch":
                    self.stamp("by-hand")
                else:
                    (self.root / "plugins" / "installed_plugins.json").write_text("{", encoding="utf-8")
                dry = self.mb("reset-to-default", "--dry-run")[1]
                self.assertIn(["disable", PID, "--scope", "user"], dry["wouldRun"])
                self.assertTrue(self.managed()["plugins"][PID]["installedByMode"])  # a dry run writes nothing
                code, out = self.mb("reset-to-default")
                self.assertEqual((code, out["failed"], out["verify"]["ok"]), (0, [], True), out)
                self.assertIs(self.plugins()[PID], False)
                self.assertEqual(self.uninstalls(), [])
                self.assertNotIn(PID, self.managed()["plugins"])
            if how == "mismatch":  # start over with a plugin the mode installs itself
                (self.root / "plugins" / "installed_plugins.json").unlink()
                self.listing(lambda items: [p for p in items if p["id"] != PID])

    def test_apply_plan_drops_stale_marks(self):
        self.switch()
        self.stamp("by-hand")
        code, out = self.apply("document", extra=False)[1:]
        self.assertEqual((code, out["failed"]), (0, []), out)
        self.assertNotIn("installedByMode", self.managed()["plugins"].get(PID, {}))
        self.mb("reset-to-default")
        self.assertIn(PID, self.plugins())

    def test_an_unknown_list_format_keeps_the_marks(self):
        self.switch()
        good = (self.fake / "plugins.json").read_text(encoding="utf-8")
        for shape in ({"items": []}, {"plugins": {PID: []}}, [{"plugin": PID}], None, "x"):
            with self.subTest(shape=shape):
                self.write_json(self.fake / "plugins.json", shape)
                code, out = self.mb("reset-to-default")
                self.assertEqual(code, 1, out)
                self.assertIn("unknown format", json.dumps(out["failed"]))
                self.assertTrue(self.managed()["plugins"][PID]["installedByMode"])
        (self.fake / "plugins.json").write_text(good, encoding="utf-8")
        self.assertEqual(self.mb("reset-to-default")[0], 0)
        self.assertNotIn(PID, self.plugins())


if __name__ == "__main__":
    unittest.main()
