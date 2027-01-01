"""What Default leaves on: default-remaining.json, scan-remaining and remove-item. Stub claude CLI, temp folders only."""
import json
import os
import sys
import unittest
from unittest import mock
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_default_uninstall as base  # noqa: E402
import test_mode_layers as layers  # noqa: E402

sys.path.insert(0, str(layers.SCRIPT.parent))
import catalog_render  # noqa: E402

THIRD = "tool@some-market"
FAKE = base.FAKE.replace('if args[0] == "mcp":', '''if args[:2] == ["mcp", "list"]:
    print("claude.ai Google Drive: https://drive.example/mcp - Connected")
    print("claude.ai Notion: https://n.example/mcp - ! Needs authentication")
    print("claude.ai Old: https://o.example/mcp - disabled")
    print("plugin:x:y: https://x.example/mcp - Connected\\\\nmine: my-server - Connected")
    sys.exit(0)
if args[:2] == ["mcp", "remove"] and os.path.exists(os.path.join(home, "fail_mcp")):
    sys.exit(1)
if args[0] == "mcp":''', 1).replace("\\\\n", "\\n").replace("item = next(", '''
if sub == "disable" and pid.endswith("@synced") and not any(p["id"] == pid for p in state):
    path = os.path.join(os.environ["CLAUDE_CONFIG_DIR"], "settings.json")
    data = json.load(open(path, encoding="utf-8")) if os.path.exists(path) else {}
    data.setdefault("enabledPlugins", {})[pid] = False
    json.dump(data, open(path, "w", encoding="utf-8"))
item = next(''', 1)
FIELDS = {"id", "name", "kind", "scope", "action_type", "action", "description", "icon_svg", "icon_badge", "color"}


class DefaultRemaining(unittest.TestCase):
    write_json, skill = staticmethod(layers.Layers.write_json), staticmethod(layers.Layers.skill)
    mb, servers, plugins, calls = (layers.Layers.mb, layers.Layers.servers, layers.Layers.plugins, layers.Layers.calls)

    def setUp(self):
        layers.Layers.setUp(self)
        (self.fake / "claude.py").write_text(FAKE, encoding="utf-8")
        self.write_json(self.fake / "plugins.json", [
            {"id": "docs@mk", "scope": "user", "enabled": True, "description": "Write documents"},
            {"id": "proj@mk", "scope": "project", "enabled": True},
            {"id": "off@mk", "scope": "user", "enabled": False},
            {"id": "slides@synced", "scope": "synced", "enabled": True},
            {"id": "gone@synced", "scope": "synced", "enabled": False},
            {"id": "agents-md@builtin", "scope": "user", "enabled": True},
            {"id": "workbench-modebar@inline", "scope": "session", "enabled": True},
            {"id": "workbench@claude-code-workbench", "scope": "user", "enabled": True}])
        self.skill(self.root / "skills" / "coding", "mode skill")
        self.skill(self.root / "skills" / "synced", "claude.ai skills")

    def file(self):
        return json.loads((self.root / "workbench-state" / "default-remaining.json").read_text(encoding="utf-8"))

    def ids(self, items=None):
        return {(i["kind"], i["id"]) for i in (self.file()["items"] if items is None else items)}

    def remove(self, *args, code=0):
        got, out = self.mb("remove-item", *args)
        self.assertEqual((got, out["ok"]), (code, code == 0), out)
        self.assertEqual(self.ids(out["items"]), self.ids())
        return out

    def test_scan_lists_active_items_with_every_field(self):
        code, out = self.mb("scan-remaining", "--lang", "ko")
        self.assertEqual((code, out["items"]), (0, self.file()["items"]), out)
        self.assertEqual(set(self.file()), {"version", "items"})
        items = {i["id"]: i for i in out["items"]}
        self.assertEqual({k: (i["kind"], i["action_type"], i["action"], i["scope"]) for k, i in items.items()}, {
            "docs@mk": ("plugin", "cli_remove", "disable", "local_removable"),
            "proj@mk": ("plugin", "slash_cmd", "disable", "account_manual"),
            "slides@synced": ("plugin", "open_url", "disable", "account_manual"),
            "mine": ("mcp", "cli_remove", "remove", "local_removable"),
            "pdf-maker": ("skill", "cli_remove", "disable", "local_removable")})
        self.assertEqual(items["slides@synced"]["url"], "https://claude.ai/customize/plugins")
        self.assertEqual(items["proj@mk"]["command"], "/plugin")
        for item in items.values():
            self.assertLessEqual(FIELDS, set(item))
            self.assertTrue(catalog_render.svg_is_safe(item["icon_svg"]), item)
            self.assertRegex(item["description"], "[가-힣]")
            self.assertRegex(item["color"], "^#[0-9a-f]{6}$")
            self.assertTrue(item["icon_badge"])
        self.assertNotIn("mine-key", json.dumps(out))

    def account(self, *names):
        """The desktop app's manifest for this account; its plugins are not in `claude plugin list`."""
        folder = Path(self.env["WORKBENCH_APP_DATA"]) / "app_x" / "rpm" / "aaaaaaaa" / "bbbbbbbb"
        self.env.update(CLAUDE_CODE_ACCOUNT_UUID="aaaaaaaa-1", CLAUDE_CODE_ORGANIZATION_UUID="bbbbbbbb-1")
        self.write_json(folder / "manifest.json", {"plugins": [{"id": "plugin_%d" % i} for i in range(len(names))]})
        for i, name in enumerate(names):
            self.write_json(folder / ("plugin_%d" % i) / ".claude-plugin" / "plugin.json", {"name": name})

    def test_account_plugins_the_cli_does_not_list_are_shown_and_switched_off(self):
        self.account("Notes")
        code, out = self.mb("scan-remaining")
        self.assertEqual(code, 0, out)
        self.assertIn("Notes@synced", [i["id"] for i in out["items"]])
        code, out = self.mb("reset-to-default")
        self.assertEqual(code, 0, out)
        self.assertIn(["plugin", "disable", "Notes@synced", "--scope", "user", "--json"],
                      [c["args"] for c in self.calls()])

    def test_account_plugin_switched_off_locally_is_still_listed_for_the_app(self):
        self.account("Notes")
        self.write_json(self.root / "settings.json", {"enabledPlugins": {"notes@synced": False}})  # the CLI lowercases
        code, out = self.mb("scan-remaining")
        self.assertEqual(code, 0, out)
        self.assertIn("Notes@synced", [i["id"] for i in out["items"]])
        code, out = self.mb("reset-to-default", "--dry-run")
        self.assertNotIn("Notes@synced", json.dumps(out.get("wouldRun", [])), out)

    def test_default_writes_the_file_clears_the_task_and_sets_the_mode(self):
        task = self.root / "workbench-state" / "active-task.json"
        for _ in range(2):  # also when everything is already at the baseline
            self.write_json(task, {"mode": "coding"})
            self.assertEqual(self.mb("reset-to-default", "--dry-run")[0], 0)
            self.assertTrue(task.exists())
            code, out = self.mb("reset-to-default")
            self.assertEqual(code, 0, out)
            self.assertFalse(task.exists())
            self.assertEqual((self.root / "mode").read_text(encoding="utf-8").strip(), "default")
            self.assertEqual(self.ids(), {("plugin", "proj@mk"),  # slides@synced was turned off, so it is not listed
                                          ("mcp", "mine")})
            self.assertEqual(self.ids(out["remaining"]), self.ids())
            (self.root / "workbench-state" / "default-remaining.json").unlink()
            (self.root / "mode").unlink()
        self.assertTrue(out["baseline"])

    def connectors(self):
        return {i["id"]: i for i in self.file()["items"] if i["kind"] == "connector"}

    def test_the_cli_list_never_adds_a_connector(self):  # the stub lists "claude.ai Google Drive ... Connected"
        self.assertEqual(self.mb("scan-remaining")[0], 0)
        self.assertEqual(self.connectors(), {})

    def test_connectors_come_only_from_the_given_list(self):
        given = [{"id": "a", "name": "Google Drive"}, {"id": "b", "name": "GitHub"}, {"id": "c", "name": "claude DOCS"},
                 {"id": "d", "name": "Off", "status": "needs_auth"}]
        path = self.fake / "connectors.json"
        self.write_json(path, given)
        for args in (("--connectors-file", str(path)), ("--connectors-json", json.dumps(given))):
            for command in ("scan-remaining", "reset-to-default"):
                self.assertEqual(self.mb(command, *args)[0], 0)
                items = self.connectors()
                self.assertEqual(set(items), {"Google Drive", "GitHub"})
                self.assertNotEqual(items["GitHub"]["color"], items["Google Drive"]["color"])
                for item in items.values():
                    self.assertEqual(item["url"], "https://claude.ai/settings/connectors")
                    self.assertTrue(catalog_render.svg_is_safe(item["icon_svg"]), item)

    def test_known_connectors_have_their_own_icon_and_unknown_ones_a_fallback(self):
        import mode_backup
        names = sorted(mode_backup.CONNECTOR_LOOK) + ["Acme CRM"]
        self.assertEqual(self.mb("scan-remaining", "--lang", "ko", "--connectors-json", json.dumps(names))[0], 0)
        items = self.connectors()
        self.assertEqual(len({i["icon_svg"] for i in items.values()}), len(names))
        for name, item in items.items():
            self.assertTrue(catalog_render.svg_is_safe(item["icon_svg"]), name)
            self.assertRegex(item["description"], "[가-힣]")
        self.assertIn("Acme CRM", items["Acme CRM"]["description"])

    def test_a_bad_connectors_list_keeps_the_old_file(self):
        self.mb("scan-remaining", "--connectors-json", '["GitHub"]')
        for bad in ("{}", "not json", "[1]"):
            code, out = self.mb("scan-remaining", "--connectors-json", bad)
            self.assertEqual((code, out["ok"]), (1, False), out)
            self.assertEqual(set(self.connectors()), {"GitHub"})

    def test_a_plugin_shows_its_own_icon_png_else_the_drawn_tile(self):
        folder = self.root / "plugins" / "marketplaces" / "mk" / "plugins" / "docs" / ".claude-plugin"
        folder.mkdir(parents=True)
        (folder / "icon.png").write_bytes(b"\x89PNG\r\n\x1a\nstub")
        self.assertEqual(self.mb("scan-remaining")[0], 0)
        items = {i["id"]: i for i in self.file()["items"]}
        self.assertIn('href="data:image/png;base64,', items["docs@mk"]["icon_svg"])
        self.assertTrue(catalog_render.svg_is_safe(items["proj@mk"]["icon_svg"]))

    def test_dry_run_writes_no_file(self):
        self.mb("reset-to-default", "--dry-run")
        self.assertFalse((self.root / "workbench-state").exists())

    def test_default_uninstalls_a_third_party_plugin_only_when_a_mode_installed_it(self):
        self.write_json(self.fake / "plugins.json", [
            {"id": THIRD, "scope": "user", "enabled": True}, {"id": "docs@mk", "scope": "user", "enabled": True}])
        self.write_json(self.root / "plugins" / "installed_plugins.json", {"version": 2, "plugins": {
            p: [{"scope": "user", "installedAt": "t1"}] for p in (THIRD, "docs@mk")}})
        self.write_json(self.root / "workbench-state" / "managed.json", {"plugins": {
            THIRD: {"enabledBefore": False, "installedByMode": True, "installedAt": "t1"},
            "docs@mk": {"enabledBefore": False}}})
        code, out = self.mb("reset-to-default")
        self.assertEqual((code, out["verify"]["ok"]), (0, True), out)
        self.assertEqual(self.plugins(), {"docs@mk": False})

    def test_remove_plugin_only_disables_it(self):
        self.remove("plugin", "docs@mk")
        self.assertIs(self.plugins()["docs@mk"], False)
        self.assertNotIn(("plugin", "docs@mk"), self.ids())

    def test_remove_mcp_saves_the_config_first(self):
        out = self.remove("mcp", "mine")
        self.assertEqual(self.servers(), {})
        saved = json.loads(Path(out["backup"]).read_text(encoding="utf-8"))
        self.assertEqual((saved["name"], saved["config"]), ("mine", self.mine))
        self.assertTrue(Path(out["backup"]).is_relative_to(self.root / "workbench-state"))
        self.assertNotIn(("mcp", "mine"), self.ids())

    def test_a_backup_that_cannot_be_narrowed_is_noted(self):
        import mode_backup
        warnings = []
        # only this module sees Windows: os.name itself would make pathlib build a WindowsPath here
        windows = mock.Mock(wraps=os, O_WRONLY=os.O_WRONLY, O_CREAT=os.O_CREAT, O_EXCL=os.O_EXCL)
        windows.name = "nt"
        with mock.patch.object(mode_backup, "os", windows), mock.patch.object(mode_backup, "windows_only_me", return_value=False):
            store = mock.Mock(root=Path(str(self.root)))
            path = mode_backup.backup_server(store, "x", {"env": {"K": "secret-value"}}, warnings)
        self.assertTrue(path.is_file())
        self.assertEqual(len(warnings), 1)
        self.assertNotIn("secret-value", warnings[0])

    def test_a_failed_mcp_removal_is_reported(self):
        (self.fake / "fail_mcp").write_text("x", encoding="utf-8")
        self.assertTrue(self.remove("mcp", "mine", code=1)["problem"])
        self.assertEqual(self.servers(), {"mine": self.mine})
        self.assertIn(("mcp", "mine"), self.ids())

    def test_remove_skill_moves_it_and_never_overwrites(self):
        self.remove("skill", "pdf-maker")
        self.assertTrue((self.root / "skills-off" / "pdf-maker" / "SKILL.md").is_file())
        self.assertNotIn(("skill", "pdf-maker"), self.ids())
        self.skill(self.root / "skills" / "pdf-maker", "a newer copy")
        self.remove("skill", "pdf-maker", code=1)
        self.assertIn("newer", (self.root / "skills" / "pdf-maker" / "SKILL.md").read_text(encoding="utf-8"))
        self.assertIn("Make PDF", (self.root / "skills-off" / "pdf-maker" / "SKILL.md").read_text(encoding="utf-8"))

    def test_protected_and_unlisted_items_are_refused_whatever_the_file_says(self):
        refused = [("plugin", "agents-md@builtin"), ("plugin", "workbench-modebar@inline"), ("plugin", "slides@synced"),
                   ("plugin", "workbench@claude-code-workbench"), ("plugin", "proj@mk"), ("plugin", "off@mk"),
                   ("plugin", "gone@mk"), ("skill", "coding"), ("skill", "synced"), ("skill", "../skills/pdf-maker"),
                   ("mcp", "nope"), ("connector", "Google Drive"), ("agent", "x"), ("plugin",), ()]
        forged = [{"kind": a[0], "id": a[1], "action_type": "cli_remove"} for a in refused if len(a) == 2]
        before = self.plugins()
        for args in refused:
            with self.subTest(args=args):
                self.write_json(self.root / "workbench-state" / "default-remaining.json", {"version": 1, "items": forged})
                self.assertTrue(self.remove(*args, code=1)["problem"])
        self.assertEqual((self.plugins(), self.servers()), (before, {"mine": self.mine}))
        self.assertTrue((self.root / "skills" / "coding").is_dir() and (self.root / "skills" / "pdf-maker").is_dir())
        self.assertEqual({tuple(c["args"][:2]) for c in self.calls()}, {("plugin", "list")})

    def test_nothing_left_gives_an_empty_list(self):
        (self.fake / "claude.py").write_text(FAKE.replace("claude.ai Google", "Google"), encoding="utf-8")
        self.write_json(self.fake / "plugins.json", [])
        self.write_json(self.root / ".claude.json", {})
        self.assertEqual(self.mb("reset-to-default")[0], 0)
        self.assertEqual(self.file(), {"version": 1, "items": []})

    def test_an_unreadable_state_never_looks_like_nothing_left(self):
        self.mb("scan-remaining")
        before = self.file()
        (self.fake / "fail_list").write_text("x", encoding="utf-8")
        code, out = self.mb("scan-remaining")
        self.assertEqual((code, out["ok"], self.file()), (1, False, before))


if __name__ == "__main__":
    unittest.main()
