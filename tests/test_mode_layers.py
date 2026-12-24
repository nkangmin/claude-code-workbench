"""mode_backup.py: the 4 layers (plugins, MCP servers, external skills, local skills/agents) through apply, undo
and Default. Only a temporary CLAUDE_CONFIG_DIR and a stub claude CLI are used; the real ~/.claude is never read."""
import io
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "templates" / "basic" / ".claude" / "skills" / "mode-default" / "mode_backup.py"
sys.dont_write_bytecode = True
SECRET = "s3cret-value-123"

FAKE_CLAUDE = r'''
import json, os, sys
home = os.environ["FAKE_HOME"]
args = sys.argv[1:]
with open(os.path.join(home, "calls.log"), "a", encoding="utf-8") as log:
    log.write(json.dumps({"args": args, "ccd": os.environ.get("CLAUDE_CONFIG_DIR")}) + "\n")
if args[0] == "mcp":
    ccd = os.environ.get("CLAUDE_CONFIG_DIR")
    if not ccd:
        sys.exit(3)  # never fall back to the real ~/.claude.json
    path = os.path.join(ccd, ".claude.json")
    data = json.load(open(path, encoding="utf-8")) if os.path.exists(path) else {}
    servers = data.setdefault("mcpServers", {})
    rest = [a for a in args[1:] if a not in ("--scope", "user")]
    if rest[0] == "add-json":
        if os.path.exists(os.path.join(home, "fail_mcp")) or rest[1] in servers:
            sys.exit(1)
        servers[rest[1]] = json.loads(rest[2])
    elif rest[0] == "remove":
        if rest[1] not in servers:
            sys.exit(1)
        del servers[rest[1]]
    json.dump(data, open(path, "w", encoding="utf-8"))
    print("done"); sys.exit(0)
state_file = os.path.join(home, "plugins.json")
state = json.load(open(state_file, encoding="utf-8"))
if args[:2] == ["plugin", "list"]:
    if os.path.exists(os.path.join(home, "fail_list")):
        sys.exit(1)
    print(json.dumps(state)); sys.exit(0)
sub, pid = args[1], args[2]
if os.path.exists(os.path.join(home, "fail_plugin")):
    sys.exit(1)
item = next((p for p in state if p["id"] == pid), None)
if item is not None and sub in ("enable", "disable"):
    item["enabled"] = sub == "enable"
json.dump(state, open(state_file, "w", encoding="utf-8"))
if os.path.exists(os.path.join(home, "break_list")):
    open(os.path.join(home, "fail_list"), "w").close()
print(json.dumps({"outcome": "ok"}))
'''


def call_main(argv, env, cwd):
    """Run mode_backup.main() in this process with os.environ = env; -> (code, stdout text)."""
    import importlib.util
    spec = importlib.util.spec_from_file_location("_layers_mode_backup", str(SCRIPT))
    module = importlib.util.module_from_spec(spec)
    saved = sys.stdin, sys.stdout, os.environ.copy(), os.getcwd()
    sys.path.insert(0, str(SCRIPT.parent))
    out = io.BytesIO()
    try:
        os.environ.clear()
        os.environ.update(env)
        os.chdir(cwd)
        sys.stdin = io.TextIOWrapper(io.BytesIO(b""), encoding="utf-8")
        sys.stdout = io.TextIOWrapper(out, encoding="utf-8", newline="\n", write_through=True)
        spec.loader.exec_module(module)
        code = module.main(list(argv)) or 0
        sys.stdout.flush()
        return code, out.getvalue().decode("utf-8")
    finally:
        os.chdir(saved[3])
        sys.stdin, sys.stdout = saved[:2]
        os.environ.clear()
        os.environ.update(saved[2])
        sys.path.remove(str(SCRIPT.parent))


class Layers(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name).resolve()
        self.root, self.fake, self.project = base / "claude", base / "fake", base / "proj"
        for folder in (self.root, self.fake, self.project):
            folder.mkdir()
        (self.fake / "claude.py").write_text(FAKE_CLAUDE, encoding="utf-8")
        (self.fake / "plugins.json").write_text(json.dumps([
            {"id": "docs@mk", "scope": "user", "enabled": True, "description": "Write docx and pdf documents and reports"},
            {"id": "slides@synced", "scope": "managed", "enabled": True, "description": "Make powerpoint slides"},
            {"id": "workbench@claude-code-workbench", "scope": "user", "enabled": True,
             "description": "Safety hooks and document report helpers"}]), encoding="utf-8")
        self.env = dict(os.environ, FAKE_HOME=str(self.fake), CLAUDE_CONFIG_DIR=str(self.root),
                        WORKBENCH_APP_DATA=str(base / "app"),  # never the real app data
                        WORKBENCH_CLAUDE_BIN=json.dumps([sys.executable, str(self.fake / "claude.py")]))
        self.mine = {"command": "my-server", "env": {"KEY": "mine-key"}}
        self.write_json(self.root / ".claude.json", {"numStartups": 3, "mcpServers": {"mine": self.mine}})
        self.skill(self.root / "skills" / "pdf-maker", "Make PDF and docx office documents")
        self.source = self.root / "plugins" / "marketplaces" / "mk" / "skills" / "sql-helper"
        self.skill(self.source, "Write SQL queries")
        (self.source / "ref.txt").write_text("reference", encoding="utf-8")
        self.gh = {"command": "npx", "args": ["-y", "gh-mcp"], "env": {"GH_TOKEN": SECRET}}
        self.extra = self.project / "extra.json"
        self.write_json(self.extra, {"mcp": [{"name": "gh", "config": self.gh}],
                                     "skills": [{"name": "sql-helper", "source": str(self.source)}]})

    @staticmethod
    def write_json(path, data):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(data), encoding="utf-8")

    @staticmethod
    def skill(path, desc):
        path.mkdir(parents=True, exist_ok=True)
        (path / "SKILL.md").write_text("---\nname: %s\ndescription: %s\n---\n" % (path.name, desc), encoding="utf-8")

    def mb(self, *args):
        code, text = call_main([*args, "--claude-dir", str(self.root)], self.env, str(self.project))
        self.assertNotIn(SECRET, text)  # env values are never printed
        return code, json.loads(text)

    def servers(self):
        return json.loads((self.root / ".claude.json").read_text(encoding="utf-8")).get("mcpServers", {})

    def plugins(self):
        return {p["id"]: p["enabled"] for p in json.loads((self.fake / "plugins.json").read_text(encoding="utf-8"))}

    def calls(self):
        path = self.fake / "calls.log"
        return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()] if path.exists() else []

    def plan(self, mode="coding", extra=True):
        args = ["plan-mode", mode, "--save-plan", "--project-dir", str(self.project)]
        code, plan = self.mb(*(args + (["--file", str(self.extra)] if extra else [])))
        self.assertEqual(code, 0, plan)
        self.assertNotIn(SECRET, Path(plan["planFile"]).read_text(encoding="utf-8"))
        return plan

    def apply(self, mode="coding", extra=True):
        plan = self.plan(mode, extra)
        code, out = self.mb("apply-plan", "--plan", plan["planFile"])
        return plan, code, out

    def assert_baseline(self):
        self.assertEqual(self.servers(), {"mine": self.mine})
        self.assertTrue((self.root / "skills" / "pdf-maker").is_dir())
        self.assertFalse((self.root / "skills" / "sql-helper").exists())
        self.assertEqual(self.plugins(), {"docs@mk": True, "slides@synced": True, "workbench@claude-code-workbench": True})

    def assert_switched(self):
        self.assertEqual(self.servers(), {"mine": self.mine, "gh": self.gh})
        self.assertTrue((self.root / "skills" / "sql-helper" / "ref.txt").is_file())
        self.assertTrue((self.root / "skills-off" / "pdf-maker").is_dir())
        self.assertEqual(self.plugins(), {"docs@mk": False, "slides@synced": False, "workbench@claude-code-workbench": True})

    def test_apply_then_undo_covers_all_four_layers(self):
        plan, code, out = self.apply()
        kinds = {(e["kind"], e["id"], e.get("action")) for e in plan["auto_enable"] + plan["auto_disable"]}
        self.assertTrue({("mcp", "gh", "add"), ("external-skill", "sql-helper", "add"), ("skill", "pdf-maker", "move"),
                         ("plugin", "docs@mk", "disable"), ("plugin", "slides@synced", "disable")} <= kinds, kinds)
        self.assertNotIn("workbench@claude-code-workbench", {e["id"] for e in plan["auto_disable"]})
        self.assertEqual((code, out["failed"]), (0, []), out)
        self.assert_switched()
        self.assertEqual(out["mcp"], [{"name": "gh", "action": "add"}])
        self.assertTrue(out["verify"]["ok"], out["verify"])
        text = "\n".join(out["verify"]["text"])
        for line in ("plugins: 3 -> 1", "mcp: 1 -> 2 (+gh)", "externalSkills: 0 -> 1 (+sql-helper)", "-skills/pdf-maker"):
            self.assertIn(line, text)
        managed = (self.root / "workbench-state" / "managed.json").read_text(encoding="utf-8")
        self.assertNotIn(SECRET, managed)
        self.assertEqual(set(json.loads(managed)["mcp"]), {"gh"})
        code, ver = self.mb("verify")
        self.assertEqual((code, ver["problems"]), (0, []), ver)
        self.assertIn("mcp: 1 -> 2 (+gh)", ver["text"])
        self.assertTrue(all(c["ccd"] == str(self.root) for c in self.calls() if c["args"][0] == "mcp"))
        code, out = self.mb("undo-plan")
        self.assertEqual((code, out["failed"]), (0, []), out)
        self.assertTrue(out["verify"]["ok"], out["verify"])
        self.assert_baseline()
        self.assertTrue((self.root / "skills-off" / "sql-helper").is_dir())  # parked, never deleted

    def test_default_resets_all_layers_and_undo_restores_exactly(self):
        self.apply()
        code, out = self.mb("reset-to-default")
        self.assertEqual((code, out["failed"], out["mode"]), (0, [], "default"), out)
        self.assertEqual(self.servers(), {"mine": self.mine})
        self.assertTrue((self.root / "skills-off" / "pdf-maker").is_dir())  # v5.2: parked, back on the next mode
        self.assertFalse((self.root / "skills" / "sql-helper").exists())
        self.assertEqual(self.plugins(), {"docs@mk": False, "slides@synced": False, "workbench@claude-code-workbench": True})
        self.assertTrue(out["verify"]["ok"], out["verify"])
        self.assertEqual(out["mcp"], [{"name": "gh", "action": "remove"}])
        self.assertEqual(self.mb("reset-to-default")[1].get("baseline"), True)  # a repeat changes nothing
        code, out = self.mb("undo-plan")
        self.assertEqual((code, out["failed"]), (0, []), out)
        self.assert_switched()  # the removed server comes back with its exact config
        code, ver = self.mb("verify")
        self.assertEqual(code, 0, ver)

    def test_default_turns_off_synced_plugins_without_any_mode(self):
        self.write_json(self.fake / "plugins.json", [
            {"id": "slides@synced", "scope": "synced", "enabled": True},
            {"id": "agents-md@builtin", "scope": "user", "enabled": True},
            {"id": "workbench-modebar@inline", "scope": "session", "enabled": True},
            {"id": "workbench@claude-code-workbench", "scope": "user", "enabled": True}])
        start = self.plugins()
        code, dry = self.mb("reset-to-default", "--dry-run")
        self.assertEqual((code, dry["wouldRun"]), (0, [["disable", "slides@synced", "--scope", "user"]]), dry)
        self.assertEqual(self.plugins(), start)
        code, out = self.mb("reset-to-default")
        self.assertEqual((code, out["failed"], [m["id"] for m in out["manual_only"]]), (0, [], ["mine"]), out)  # the user's MCP server
        self.assertEqual(self.plugins(), dict(start, **{"slides@synced": False}))
        self.assertTrue(self.mb("reset-to-default", "--dry-run")[1].get("baseline"))
        self.assertEqual(self.mb("undo-plan")[0], 0)
        self.assertEqual(self.plugins(), start)

    def test_verify_never_calls_a_synced_plugin_fully_off(self):
        manifest = self.fake.parent / "app" / "acct" / "rpm" / "a" / "b" / "manifest.json"
        self.write_json(manifest, {"plugins": [{"name": "0f-uuid", "displayName": "Slides"}]})
        before = manifest.read_bytes()
        self.assertEqual(self.mb("verify")[1]["manual_only"], [])  # still on: nothing to claim
        out = self.apply()[2]
        self.assertEqual([m["id"] for m in out["verify"]["manual_only"]], ["slides@synced"], out["verify"])
        code, ver = self.mb("verify", "--lang", "ko")
        self.assertEqual((code, ver["manual_only"][0]["appManifest"]), (0, str(manifest)), ver)
        self.assertIn("slides@synced: 로컬 설정에 꺼짐 표시 · claude.ai 계정 항목이라 앱/웹에서 직접 해제해야 합니다", ver["text"])
        self.assertEqual(manifest.read_bytes(), before)

    def test_a_picked_plugin_that_is_off_gets_enabled(self):
        self.write_json(self.fake / "plugins.json", [
            {"id": "docs@mk", "scope": "user", "enabled": False, "description": "Write docx reports"},
            {"id": "org@mk", "scope": "managed", "enabled": False}])
        self.write_json(self.extra, {"install": [{"id": "docs@mk"}, {"id": "org@mk"}]})
        plan = self.plan("coding")
        self.assertEqual([(e["id"], e["action"]) for e in plan["auto_enable"] if e["kind"] == "plugin"],
                         [("docs@mk", "enable")], plan)
        self.assertEqual([e["id"] for e in plan["manual_only"]], ["org@mk"])
        self.assertFalse({"docs@mk", "org@mk"} & {e["id"] for e in plan["keep"]})
        code, out = self.mb("apply-plan", "--plan", plan["planFile"])
        self.assertEqual((code, self.plugins()), (0, {"docs@mk": True, "org@mk": False}), out)
        self.assertEqual(self.mb("undo-plan")[0], 0)
        self.assertFalse(self.plugins()["docs@mk"])

    def test_default_removes_the_active_task_file(self):
        task = self.root / "workbench-state" / "active-task.json"
        self.write_json(task, {"mode": "design", "path": ["x"]})
        self.mb("reset-to-default", "--dry-run")
        self.assertTrue(task.exists())
        self.assertEqual(self.mb("reset-to-default")[0], 0)
        self.assertFalse(task.exists())

    def test_design_is_a_work_mode(self):
        (self.root / "agents").mkdir()
        for name in ("implementer", "debugger"):
            (self.root / "agents" / (name + ".md")).write_text("---\ndescription: d\n---\n", encoding="utf-8")
        for name in ("design", "디자인"):
            self.skill(self.root / "skills" / name, "Write docx reports")
        plan, code, out = self.apply("design", extra=False)
        off = {e["id"] for e in plan["auto_disable"]}
        self.assertIn("debugger", off, plan)
        self.assertFalse(off & {"implementer", "design", "디자인"}, plan)
        self.assertEqual((code, self.mb("status")[1]["mode"]), (0, "design"), out)

    def test_switching_parks_what_the_new_mode_does_not_want(self):
        self.apply()
        plan, code, out = self.apply("document", extra=False)
        self.assertIn(("mcp", "gh", "remove"), {(e["kind"], e["id"], e["action"]) for e in plan["auto_disable"]})
        self.assertEqual((code, out["failed"]), (0, []), out)
        self.assertEqual(self.servers(), {"mine": self.mine})
        self.assertTrue((self.root / "skills-off" / "sql-helper").is_dir())
        self.assertFalse((self.root / "skills" / "sql-helper").exists())
        plan = self.plan("coding", extra=False)  # back to the mode that added it: unparked
        self.assertIn(("external-skill", "sql-helper", "unpark"),
                      {(e["kind"], e["id"], e.get("action")) for e in plan["auto_enable"]})
        code, out = self.mb("undo-plan")
        self.assertEqual((code, out["failed"]), (0, []), out)
        self.assert_switched()

    def test_a_switch_parks_local_skills_it_does_not_call_for_and_undo_restores_them(self):
        for name, about in (("odd", "does a thing"), ("helper", "planning and memory helper"), ("coder", "lint and test code"),
                            ("handoff", "hand off"), ("synced", "claude.ai skills")):
            self.skill(self.root / "skills" / name, about)
        (self.root / "skills" / "no-skill-file").mkdir(parents=True)
        before = sorted(p.name for p in (self.root / "skills").iterdir())
        plan = self.plan()
        code, out = self.mb("apply-plan", "--plan", plan["planFile"])
        self.assertEqual((code, out["failed"]), (0, []), out)
        off = {p.name for p in (self.root / "skills-off").iterdir()}
        self.assertTrue({"odd", "helper"} <= off, off)
        self.assertFalse(off & {"coder", "handoff", "synced", "no-skill-file"}, off)
        code, out = self.mb("undo-plan")
        self.assertEqual((code, out["failed"]), (0, []), out)
        self.assertEqual(sorted(p.name for p in (self.root / "skills").iterdir()), before)

    def test_servers_and_skills_the_modes_did_not_add_are_never_touched(self):
        self.skill(self.root / "skills" / "taken", "local one for code")
        other = self.root / "plugins" / "marketplaces" / "mk" / "skills" / "taken"
        self.skill(other, "marketplace one")
        outside = self.project / "evil"
        self.skill(outside, "outside")
        self.write_json(self.extra, {"mcp": [{"name": "mine", "config": {"command": "other"}},
                                             {"name": "bad name;", "config": {"command": "x"}}],
                                     "skills": [{"name": "taken", "source": str(other)},
                                                {"name": "evil", "source": str(outside)},
                                                {"name": "esc", "source": str(self.source) + "/../../../../../../proj/evil"},
                                                {"name": "../up", "source": str(self.source)},
                                                {"name": "handoff", "source": str(self.source)}]})
        plan = self.plan()
        self.assertFalse([e for e in plan["auto_enable"] if e["kind"] in ("mcp", "external-skill")], plan["auto_enable"])
        code, out = self.mb("apply-plan", "--plan", plan["planFile"])
        self.assertEqual(self.servers()["mine"], self.mine)
        self.assertIn("local one", (self.root / "skills" / "taken" / "SKILL.md").read_text(encoding="utf-8"))
        self.assertFalse((self.root / "skills" / "evil").exists())
        hand = {"mode": "coding", "auto_disable": [{"kind": "mcp", "id": "mine", "action": "remove"},
                                                   {"kind": "external-skill", "id": "taken", "action": "park"}],
                "auto_enable": [{"kind": "external-skill", "id": "evil", "action": "add", "source": str(outside)}]}
        hand_file = self.project / "hand.json"
        self.write_json(hand_file, hand)
        code, out = self.mb("apply-plan", "--plan", str(hand_file))
        self.assertEqual(code, 1)
        self.assertEqual({f["name"] for f in out["failed"]}, {"mine", "taken", "evil"}, out)
        self.assertEqual(self.servers()["mine"], self.mine)
        self.assertTrue((self.root / "skills" / "taken").is_dir())
        self.assertFalse((self.root / "skills" / "evil").exists())
        self.assertFalse(any(c["args"][:2] == ["mcp", "remove"] for c in self.calls()))

    def test_source_with_a_link_is_refused(self):
        try:
            os.symlink(str(self.project), str(self.source / "link"), target_is_directory=True)
        except (OSError, NotImplementedError):
            self.skipTest("cannot create symlinks here")
        plan = self.plan()
        self.assertNotIn("sql-helper", {e["id"] for e in plan["auto_enable"]})

    def test_partial_failure_stays_undoable(self):
        (self.fake / "fail_mcp").write_text("x", encoding="utf-8")
        plan, code, out = self.apply()
        self.assertEqual(code, 1)
        self.assertEqual([f["name"] for f in out["failed"]], ["gh"], out)
        self.assertTrue((self.root / "skills" / "sql-helper").is_dir())
        self.assertEqual(self.mb("status")[1]["current"]["mcp"], [])  # only what really happened is recorded
        self.assertTrue(out["verify"]["ok"])  # the backup matches the disk
        self.assertIn("mcp: 1 -> 1 (no change)", out["verify"]["text"])
        code, out = self.mb("undo-plan")
        self.assertEqual((code, out["failed"]), (0, []), out)
        self.assert_baseline()

    def test_verify_reports_a_change_that_was_reverted_outside(self):
        self.apply()
        servers = json.loads((self.root / ".claude.json").read_text(encoding="utf-8"))
        del servers["mcpServers"]["gh"]
        self.write_json(self.root / ".claude.json", servers)
        code, ver = self.mb("verify")
        self.assertEqual(code, 1)
        self.assertIn("MCP server gh is missing", ver["problems"])

    def test_dry_run_changes_nothing_and_cards_show_new_kinds(self):
        plan = self.plan()
        before = sorted(p.relative_to(self.root).as_posix() for p in self.root.rglob("*"))
        calls = len(self.calls())
        code, out = self.mb("apply-plan", "--plan", plan["planFile"], "--dry-run")
        self.assertEqual(code, 0, out)
        self.assertIn(["mcp", "add-json", "--scope", "user", "gh"], out["wouldRun"])
        self.assertEqual(len(self.calls()), calls)
        self.assertEqual(before, sorted(p.relative_to(self.root).as_posix() for p in self.root.rglob("*")))
        code, cards = self.mb("render-cards", "--plan", plan["planFile"], "--lang", "en")
        self.assertEqual(code, 0, cards)
        self.assertIn("MCP server", json.dumps(cards))
        self.assertIn("External skill", json.dumps(cards))

    def test_status_hides_configs_but_the_backup_keeps_them(self):
        self.gh = {"command": "npx", "args": ["--token", SECRET], "env": {"GH_TOKEN": SECRET}}
        web = {"type": "http", "url": "https://h.example/mcp?key=" + SECRET, "headers": {"Authorization": SECRET}}
        self.write_json(self.extra, {"mcp": [{"name": "gh", "config": self.gh}, {"name": "web", "config": web}]})
        self.apply()  # mb() checks that no output contains SECRET
        self.assertEqual(self.servers()["web"], web)
        self.mb("reset-to-default")
        code, status = self.mb("status")
        self.assertEqual({e["config"] for e in status["current"]["mcp"]}, {"<hidden>"})
        self.assertIn(SECRET, (self.root / "mode-backup.json").read_text(encoding="utf-8"))
        self.assertEqual(self.mb("undo-plan")[0], 0)
        self.assertEqual(self.servers()["web"], web)

    def test_retried_undo_finishes_after_a_failed_plugin_call(self):
        self.apply()
        (self.fake / "fail_plugin").write_text("x", encoding="utf-8")
        code, out = self.mb("undo-plan")
        self.assertEqual(code, 1, out)
        self.assertNotIn("popped", out)
        self.assertNotIn("gh", self.servers())  # removed in the first run
        (self.fake / "fail_plugin").unlink()
        code, out = self.mb("undo-plan")
        self.assertEqual((code, out["failed"], out.get("popped")), (0, [], True), out)
        self.assert_baseline()

    def test_a_pick_that_leaves_a_server_out_removes_it_in_the_same_mode(self):
        self.apply()
        self.write_json(self.extra, {"mcp": [], "skills": []})
        plan = self.plan()
        off = {(e["kind"], e["id"], e.get("action")) for e in plan["auto_disable"]}
        self.assertTrue({("mcp", "gh", "remove"), ("external-skill", "sql-helper", "park")} <= off, off)
        self.assertNotIn("mine", {e["id"] for e in plan["auto_disable"]})
        self.assertEqual(self.plan(extra=False)["auto_disable"], [])  # no pick: the same mode keeps its own

    def test_pending_configs_do_not_outlive_the_plan(self):
        pending = self.root / "workbench-state" / "mcp-pending.json"
        self.plan()
        self.assertTrue(pending.is_file())
        self.plan(extra=False)  # a new plan replaces the old one
        self.assertFalse(pending.exists())
        self.plan()
        self.assertEqual(self.mb("clear-pending")[1]["cleared"], True)  # Cancel
        self.assertFalse(pending.exists())
        self.apply()
        self.assertFalse(pending.exists())

    def test_unknown_plugin_state_keeps_the_records(self):
        (self.fake / "break_list").write_text("x", encoding="utf-8")
        plan, code, out = self.apply()
        self.assertEqual((code, out["verify"]["ok"]), (1, False), out)
        managed = json.loads((self.root / "workbench-state" / "managed.json").read_text(encoding="utf-8"))
        self.assertEqual(set(managed["plugins"]), {"docs@mk", "slides@synced"})
        code, ver = self.mb("verify")
        self.assertEqual((code, ver["ok"]), (1, False), ver)
        self.assertIn("plugin state unknown: claude plugin list failed", ver["problems"])
        for name in ("break_list", "fail_list"):
            (self.fake / name).unlink()
        code, out = self.mb("undo-plan")
        self.assertEqual((code, out["failed"]), (0, []), out)
        self.assert_baseline()

    def test_verify_fails_when_recorded_mcp_state_is_unreadable(self):
        self.apply()
        (self.root / ".claude.json").write_text("{", encoding="utf-8")
        code, ver = self.mb("verify")
        self.assertEqual((code, ver["ok"]), (1, False), ver)
        self.assertIn("MCP state unknown: .claude.json is unreadable", ver["problems"])

    def test_a_picked_plugin_that_is_on_is_never_disabled(self):
        self.write_json(self.fake / "plugins.json", [
            {"id": "docs@mk", "scope": "user", "enabled": True, "description": "Write docx reports"},
            {"id": "org@mk", "scope": "managed", "enabled": True, "description": "Write docx reports"}])
        self.write_json(self.extra, {"install": [{"id": "docs@mk"}, {"id": "org@mk"}]})
        plan = self.plan("coding")
        ids = {key: {e["id"] for e in plan[key] if e["kind"] == "plugin"} for key in
               ("auto_disable", "manual_only", "keep")}
        self.assertEqual(ids, {"auto_disable": set(), "manual_only": set(), "keep": {"docs@mk", "org@mk"}}, plan)

    def test_default_reports_in_the_chosen_language(self):
        self.apply()
        out = self.mb("reset-to-default", "--lang", "ko")[1]
        self.assertIn("slides@synced: 로컬 설정에 꺼짐 표시 · claude.ai 계정 항목이라 앱/웹에서 직접 해제해야 합니다",
                      out["verify"]["text"], out)

    def test_cmd_wrapper_is_resolved_or_add_json_is_refused(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location("_layers_mb_direct", str(SCRIPT))
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        npm = self.project / "npm"
        exe = npm / "node_modules" / "@anthropic-ai" / "claude-code" / "bin" / "claude.exe"
        shim = npm / "claude.cmd"
        npm.mkdir()
        shim.write_text('@ECHO off\r\nSETLOCAL\r\nCALL :find_dp0\r\n'
                        '"%dp0%\\node_modules\\@anthropic-ai\\claude-code\\bin\\claude.exe"   %*\r\n', encoding="utf-8")
        self.assertIsNone(module.direct_prefix([str(shim)]))  # target missing: refuse
        store = module.Store(self.root, False)
        with self.assertRaises(module.Bad) as caught:
            module.mcp_do(store, [str(shim)], "gh", "add", self.gh)
        self.assertIn(".cmd", str(caught.exception))
        self.assertNotIn("gh", self.servers())
        exe.parent.mkdir(parents=True)
        exe.write_bytes(b"")
        self.assertEqual(module.direct_prefix([str(shim)]), [str(exe.resolve())])
        self.assertEqual(module.direct_prefix(["/x/claude"]), ["/x/claude"])


if __name__ == "__main__":
    unittest.main()
