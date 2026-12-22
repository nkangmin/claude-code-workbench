"""tools/diagnose.py on synthetic logs: counting, dedupe, privacy, broken input."""
import contextlib
import datetime
import io
import json
import os
import sys
import tempfile
import unittest
from unittest import mock

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
import diagnose  # noqa: E402

NOW = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")
SECRET = "SECRET-TEXT"
USER = "someone"  # paths are built at run time so the publish scan does not match this file


def line(kind, content, uid, stamp=NOW, **extra):
    return dict({"type": kind, "uuid": uid, "timestamp": stamp, "message": {"content": content}}, **extra)


def call(uid, name, tool_input):
    return line("assistant", [{"type": "tool_use", "id": uid, "name": name, "input": tool_input}], "a" + uid)


def result(uid, text, error=False):
    return line("user", [{"type": "tool_result", "tool_use_id": uid, "content": text, "is_error": error}], "r" + uid)


def reply(uid, mid, output, read=250_000, stamp=NOW):
    row = line("assistant", [{"type": "text", "text": SECRET}], uid, stamp)
    row["message"].update(id=mid, usage={"input_tokens": 10, "cache_creation_input_tokens": 20,
                                         "cache_read_input_tokens": read, "output_tokens": output})
    return row


def hook(uid, script, out, kind="hook_success"):
    return {"type": "attachment", "uuid": "h" + uid, "timestamp": NOW, "attachment": {
        "type": kind, "toolUseID": uid, "command": "python3 " + script,
        "stdout": json.dumps({"hookSpecificOutput": out}), "content": ""}}


def session():
    rows = [line("user", SECRET + " please", "u1"), reply("m1a", "m1", 5), reply("m1b", "m1", 40),
            call("read", "Read", {"file_path": "C:\\Users\\someone\\private\\big.py"}), result("read", "x" * 30000),
            call("web", "WebFetch", {"url": SECRET}), result("web", SECRET * 1000),
            call("write", "Write", {"file_path": "/home/" + USER + "/a.py", "content": "y" * 25000}), result("write", "ok")]
    for n in range(3):
        rows += [call("f%d" % n, "Bash", {"command": "false " + SECRET}), result("f%d" % n, SECRET, True)]
    rows += [call("rm", "Bash", {"command": "rm -rf " + SECRET}), result("rm", "ok"),
             hook("rm", "workbench_guard.py", {"permissionDecision": "ask", "permissionDecisionReason":
                                              "Workbench guard: recursive delete. " + SECRET}),
             hook("g", "workbench_read_guard.py", {"updatedInput": {"pattern": SECRET}}),
             call("deny", "Read", {"file_path": "/x/y"}),
             result("deny", "Workbench read guard: /x/y is 40 KB", True),
             {"type": "system", "subtype": "compact_boundary", "uuid": "c1", "timestamp": NOW,
              "compactMetadata": {"trigger": "auto", "preTokens": 180000}}]
    return rows


class Diagnose(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def write(self, name, rows):
        path = os.path.join(self.tmp.name, name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            f.write("".join((r if isinstance(r, str) else json.dumps(r)) + "\n" for r in rows))

    def run_tool(self, *args):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(diagnose.main(["--root", self.tmp.name] + list(args)), 0)
        return out.getvalue()

    def test_sections(self):
        self.write("p/s.jsonl", session())
        data = json.loads(self.run_tool("--json"))
        tokens = data["tokens"]
        self.assertEqual((tokens["calls"], tokens["output"], tokens["input"], tokens["calls_over_200k"]), (1, 40, 10, 1))
        leaks = {x["source"]: x for x in data["leaks"]}
        self.assertEqual(leaks["large un-ranged Read"]["cut"], 28000)
        self.assertEqual(leaks["large un-ranged Read"]["top_files"], ["big.py"])
        self.assertEqual(leaks["bulky WebFetch result"]["count"], 1)
        self.assertEqual(leaks["oversized Write input"]["chars"], 25000)
        self.assertEqual(leaks["Bash failure streak"]["failed_calls"], 3)
        self.assertEqual([x["chars"] for x in data["leaks"]], sorted((x["chars"] for x in data["leaks"]), reverse=True))
        hooks = data["hooks"]
        self.assertEqual(hooks["guard"]["asks_by_reason"], {"recursive delete": 1})
        self.assertEqual(hooks["guard"]["asks_estimated"], 1)
        self.assertEqual(hooks["read_guard"]["denies_recorded"], 1)
        self.assertEqual(hooks["read_guard"]["grep_caps_recorded"], 1)
        self.assertEqual(hooks["nudge"]["triggers_estimated"], 1)
        self.assertEqual(hooks["compactions"]["by_trigger"], {"auto": 1})
        self.assertTrue(data["recommendations"])

    def test_privacy(self):
        self.write("p/s.jsonl", session())
        for out in (self.run_tool(), self.run_tool("--json")):
            for private in (SECRET, "someone", "private", self.tmp.name):
                self.assertNotIn(private, out)

    def test_copied_lines_and_subagents(self):
        self.write("p/s.jsonl", session())
        self.write("p/resumed.jsonl", session())  # same uuids and ids
        self.write("p/s/subagents/agent.jsonl", [
            reply("sm", "m2", 7, read=1), line("assistant", [
                {"type": "tool_use", "id": "sr", "name": "Read", "input": {"file_path": "z.py"}}], "sa"),
            line("user", [{"type": "tool_result", "tool_use_id": "sr", "content": "z" * 30000}], "sb")])
        data = json.loads(self.run_tool("--json"))
        self.assertEqual((data["tokens"]["calls"], data["tokens"]["subagent_calls"]), (2, 1))
        leaks = {x["source"]: x["count"] for x in data["leaks"]}
        self.assertEqual((leaks["large un-ranged Read"], leaks["Bash failure streak"]), (1, 1))
        self.assertEqual(data["hooks"]["guard"]["asks_recorded"], 1)

    def test_days(self):
        self.write("p/s.jsonl", [reply("old", "old", 9, stamp="2000-01-01T00:00:00Z"), reply("new", "new", 1)])
        self.assertEqual(json.loads(self.run_tool("--json", "--days", "7"))["tokens"]["output"], 1)
        self.assertEqual(json.loads(self.run_tool("--json"))["tokens"]["output"], 10)

    def test_broken_and_unknown_shapes(self):
        self.write("p/s.jsonl", [
            "{not json", "[1, 2]", '"text"', "", {"type": "user", "message": "str"},
            {"type": "assistant", "message": {"content": 5, "usage": {"input_tokens": "many"}}},
            {"type": "user", "message": {"content": [1, {"type": "text", "text": 3}]}},
            {"type": "assistant", "message": {"content": [{"type": "tool_use", "id": [1], "name": 2, "input": 3}]}},
            {"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": {}, "content": [4]}]}},
            {"type": "attachment", "attachment": {"type": "hook_success", "stdout": "[1]"}},
            {"type": "system", "subtype": "compact_boundary", "compactMetadata": "x", "timestamp": 5}])
        data = json.loads(self.run_tool("--json", "--days", "7"))
        self.assertEqual(data["tokens"]["calls"], 0)
        self.assertEqual(data["hooks"]["compactions"]["recorded"], 1)

    def test_empty_folder_guesses_nothing(self):
        out = self.run_tool()
        self.assertIn("not measurable", out)
        self.assertIn("none found", out)

    def resets(self, count, write):
        rows = []
        for n in range(count):
            rows.append({"type": "system", "subtype": "compact_boundary", "uuid": "b%d" % n, "timestamp": NOW})
            for k in range(3):
                row = reply("r%d-%d" % (n, k), "r%d-%d" % (n, k), 1, read=1000)
                row["message"]["usage"].update(input_tokens=0, cache_creation_input_tokens=write)
                rows.append(row)
        return rows

    def test_handoff_cost(self):
        self.write("p/s.jsonl", self.resets(4, 40_000))
        cost = json.loads(self.run_tool("--json"))["reset_cost"]
        self.assertEqual((cost["resets"], cost["handoff_cost_estimate"], cost["suggested"]), (4, None, None))
        self.assertIn("assumption; 4 resets", self.run_tool())
        clear = [line("user", "<command-name>/clear</command-name>", "cl")]
        for k in range(3):
            row = reply("c%d" % k, "c%d" % k, 1, read=0)
            row["message"]["usage"].update(input_tokens=0, cache_creation_input_tokens=40_000)
            clear.append(row)
        self.write("p/t.jsonl", clear)
        cost = json.loads(self.run_tool("--json"))["reset_cost"]
        self.assertEqual((cost["resets"], cost["compactions"], cost["clears"]), (5, 4, 1))
        self.assertEqual(cost["handoff_cost_estimate"], 1_500_000)  # 3 x 1.25 x 40,000 / 0.1
        self.assertEqual(cost["suggested"], 1_500_000)
        self.assertIn("WORKBENCH_HANDOFF_COST=1500000", self.run_tool())

    def test_reread_tax_per_session(self):
        self.write("p/s.jsonl", [reply("a", "a", 1, read=70), reply("b", "b", 1, read=170)])
        cost = json.loads(self.run_tool("--json"))["reset_cost"]
        self.assertEqual((cost["sessions"], cost["reread_tax_median"]), (1, 1.5))  # (100 + 200) / 200

    def test_routing(self):
        def launch(uid, mid):
            row = call(uid, "Agent", {"prompt": SECRET, "model": SECRET})
            row["message"]["id"] = mid
            return row

        sub = reply("sm", "sm", 1)
        sub["message"]["model"] = "claude-haiku-" + SECRET
        self.write("p/s.jsonl", [launch("1", "m"), launch("2", "m"), launch("3", "n")])
        self.write("p/s/subagents/a.jsonl", [sub])
        out = self.run_tool("--json")
        routing = json.loads(out)["routing"]
        self.assertEqual((routing["launches"], routing["parallel_replies"], routing["largest_batch"]), (3, 1, 2))
        self.assertEqual(routing["subagent_calls_by_model"], {"haiku": 1})
        self.assertEqual((routing["assumed_parallel_bound"], routing["assumed_cheap_pass_needed"]), (2, 0.7))
        self.assertNotIn(SECRET, out + self.run_tool())

    def test_recommended_names_exist(self):
        def read(*parts):
            with open(os.path.join(REPO, *parts), encoding="utf-8") as f:
                return f.read()

        install = read("install.py")
        self.assertIn("autoCompactWindow", install)
        self.assertIn('"--lean"', install)
        self.assertIn("WORKBENCH_CONTEXT_FIRST", read("setup", "hooks", "workbench_context.py"))
        for agent in ("web-reader", "scout", "debugger", "implementer"):
            self.assertTrue(os.path.isfile(os.path.join(REPO, "setup", "agents", agent + ".md")), agent)



class Observability(unittest.TestCase):
    def test_new_counters_and_no_leaks(self):
        deny = lambda reason: {"permissionDecision": "deny", "permissionDecisionReason": reason}
        secret_path = "C:/Users/" + USER + "/private/" + SECRET + ".py"
        index = "Workbench read guard: %s is 40 KB (900 lines). Grep, then Read with offset and limit.  Index: %s" % (
            secret_path, SECRET)
        stop = lambda reason: {"type": "attachment", "uuid": "s" + reason[20:30], "timestamp": NOW,
                               "attachment": {"type": "hook_blocking_error", "toolUseID": "stop", "blockingError": reason}}
        rows = [hook("i1", "workbench_read_guard.py", deny(index)),
                result("i1", index, True),  # the same refusal as a result is counted once
                hook("s1", "workbench_read_guard.py", deny(diagnose.workbench_read_guard.SUBSUMED)),
                result("a1", "Workbench orchestrate guard: this file touches a high-risk area (%s)." % secret_path, True),
                result("b1", "Workbench guard: this is the 3rd code file edited in one turn, so it is bigger.", True),
                result("c1", "Workbench ownership guard: %s is not in the Owned files list." % secret_path, True),
                result("g1", "Workbench guard: force push. Confirm to run it.", True)]  # the Bash guard: no trigger
        rows += [stop(diagnose.workbench_stop.REASON)]
        rows += [stop(gate[1]) for gate in diagnose.workbench_modes.GATES.values()]
        with tempfile.TemporaryDirectory() as tmp:
            os.makedirs(os.path.join(tmp, "p"))
            with open(os.path.join(tmp, "p", "s.jsonl"), "w", encoding="utf-8") as f:
                f.write("".join(json.dumps(r) + "\n" for r in rows))
            data = diagnose.analyze(tmp)
        h = data["hooks"]
        self.assertEqual(h["index"]["hits_recorded"], 1)
        self.assertEqual(h["subsumed_ranges"]["blocks_recorded"], 1)
        self.assertEqual(h["orchestrate_guard"], {"a": 1, "b": 1, "c": 1})
        self.assertEqual(h["stop_gate"]["blocks_by_mode"],
                         dict.fromkeys(("coding", "document", "research", "data", "design"), 1))
        self.assertGreater(data["prefix"]["estimated_tokens"], 0)
        shown = json.dumps(data) + diagnose.text_report(data)
        with tempfile.TemporaryDirectory() as tmp:
            empty = diagnose.analyze(tmp)
        self.assertEqual(set(empty["hooks"]["stop_gate"]["blocks_by_mode"].values()), {None})
        diagnose.text_report(empty)
        for private in (SECRET, "someone", "private/"):
            self.assertNotIn(private, shown)

class TuningPlan(unittest.TestCase):
    write, run_tool = Diagnose.write, Diagnose.run_tool

    def setUp(self):
        Diagnose.setUp(self)
        env = mock.patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": self.tmp.name})
        env.start()
        self.addCleanup(env.stop)

    def plan(self):
        return json.loads(self.run_tool("--tuning-plan", "--json"))

    def turn(self, uid, note, agent=None):
        rows = [line("user", SECRET + " do it", "p" + uid),
                {"type": "attachment", "uuid": "n" + uid, "timestamp": NOW, "attachment": {
                    "type": "hook_additional_context", "hookEvent": "UserPromptSubmit", "content": [note]}}]
        if agent:
            rows.append(call("g" + uid, "Agent", {"subagent_type": agent, "prompt": SECRET}))
        return rows

    def planted(self):
        key = "sk-" + "a1b2c3d4" * 3  # built at run time so the publish scan does not match this file
        folder = "/home/" + USER + "/private/"
        rows = []
        for n in range(3):
            rows += [call("r%d" % n, "Read", {"file_path": folder + "big.py"}), result("r%d" % n, SECRET * 3000),
                     call("k%d" % n, "Read", {"file_path": folder + key}), result("k%d" % n, "x" * 30000),
                     call("b%d" % n, "Bash", {"command": "pytest " + key}),
                     result("b%d" % n, "AssertionError " + SECRET + " " + folder + key, True),
                     call("h%d" % n, "Bash", {"command": SECRET}),
                     result("h%d" % n, "Workbench guard: " + SECRET, True),
                     call("m%d" % n, "mcp__" + SECRET + "__x", {}), result("m%d" % n, SECRET, True)]
        for n in range(3):
            rows += self.turn("c%d" % n, "L2 (2 parts): scout(haiku) locates, short plan; tests decide. " + SECRET,
                              "scout" if n == 0 else SECRET)
        return rows, key

    def test_secret_looking_names_are_hidden(self):
        for name in ("password_hunter2.txt", "secret-abc1.md", "token 9.txt", "passwords_old_v2"):
            self.assertTrue(diagnose.RISKY_NAME.search(name), name)
        for name in ("big.py", "tokenizer.py", "secret_santa.md"):
            self.assertFalse(diagnose.RISKY_NAME.search(name), name)

    def test_numbers_and_privacy(self):
        rows, key = self.planted()
        self.write("p/s.jsonl", rows)
        self.write("p/copy.jsonl", rows)  # copied lines count once
        with open(os.path.join(self.tmp.name, "mode"), "w", encoding="utf-8") as f:
            f.write(SECRET + "\n")
        plan = self.plan()
        self.assertEqual(plan["active_mode"], "other")
        self.assertEqual(json.loads(self.run_tool("--json"))["active_mode"], "other")
        self.assertEqual({x["name"] for x in plan["top_files"]}, {"big.py", "(hidden name)"})
        self.assertEqual(plan["failure_clusters"], [{"tool": "Bash", "kind": "test failure", "count": 3},
                                                    {"tool": "mcp", "kind": "other error", "count": 3}])
        self.assertTrue(plan["rerun_pitfalls"])
        noisy = {x["tool"]: x for x in plan["noisy_tools"]}
        self.assertEqual((noisy["Read"]["oversize_results"], noisy["Bash"]["failed_results"]), (6, 3))
        self.assertEqual(plan["delegation"]["rows"], [
            {"mode": "unknown", "level": "L2", "turns": 3, "delegated": 1, "none": 2, "ratio": 0.33}])
        self.assertTrue(any("Only 1 of 3" in x["because"] for x in plan["recommendations"]))
        for out in (self.run_tool("--tuning-plan"), json.dumps(plan), self.run_tool(), self.run_tool("--json")):
            for private in (SECRET, USER, "private/", key, "pytest", "AssertionError", self.tmp.name):
                self.assertNotIn(private, out)

    def test_router_wording_gives_level_and_mode(self):
        prompt = "please fix a.py and b.py"
        rows = []
        for n, mode in enumerate(("coding", "data", "document", "design", "research")):
            rows += self.turn(str(n), diagnose.workbench_router.size_note(prompt, mode), "workbench:implementer")
        rows += self.turn("l3", diagnose.workbench_router.L3_NOTE)
        rows += self.turn("m", "L2 (2 parts): x\n" + diagnose.workbench_router.SWITCH.format(m="data", c="coding"))
        rows += [line("user", "plain", "u9")]
        self.write("p/s.jsonl", rows)
        data = self.plan()["delegation"]
        self.assertEqual((data["sized_turns"], data["unsized_turns"]), (7, 1))
        self.assertEqual({(x["mode"], x["level"]): (x["delegated"], x["none"]) for x in data["rows"]}, {
            ("unknown", "L2"): (1, 0), ("unknown", "L3"): (0, 1), ("coding", "L2"): (0, 1), ("data", "L2"): (1, 0),
            ("document", "L2"): (1, 0), ("design", "L2"): (1, 0), ("research", "L2"): (1, 0)})

    def test_settings_need_enough_resets(self):
        self.write("p/s.jsonl", Diagnose.resets(self, diagnose.MIN_RESETS - 1, 40_000))
        settings = self.plan()["settings"]
        self.assertEqual((settings["WORKBENCH_CONTEXT_FIRST"], settings["WORKBENCH_HANDOFF_COST"]), (None, None))
        self.assertIn("none suggested", self.run_tool("--tuning-plan"))
        rows = []
        for n in range(diagnose.MIN_RESETS + 1):
            rows.append({"type": "system", "subtype": "compact_boundary", "uuid": "e%d" % n, "timestamp": NOW})
            for k in range(3):
                row = reply("g%d-%d" % (n, k), "g%d-%d" % (n, k), 1, read=20_000 + 2_000 * k)
                row["message"]["usage"].update(input_tokens=0, cache_creation_input_tokens=40_000)
                rows.append(row)
        self.write("p/s.jsonl", rows)
        with mock.patch.multiple(diagnose.workbench_context, FIRST=100_000, HANDOFF_COST=600_000):
            settings = self.plan()["settings"]
        self.assertEqual(settings["WORKBENCH_HANDOFF_COST"], 1_500_000)
        # growth 2000 per reply, N* = sqrt(2 x 1.5M / 2000) = 39, 60000 + 2000 x 39 = 138000 -> 140000
        self.assertEqual(settings["WORKBENCH_CONTEXT_FIRST"], 140_000)

    def test_empty_logs_say_so(self):
        out = self.run_tool("--tuning-plan")
        self.assertIn("cannot be told", out)
        self.assertIn("Recommendations: 0", out)


if __name__ == "__main__":
    unittest.main()
