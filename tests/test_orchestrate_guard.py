import importlib
import io
import json
import os
import subprocess
import sys
import time
import tempfile
import unittest
import unittest.mock
from pathlib import Path

HOOK = Path(__file__).resolve().parent.parent / "setup" / "hooks" / "workbench_orchestrate_guard.py"
HOOKS = HOOK.parent


def call_hook(raw, env):
    """The hook's main() in this process (stdin `raw`, os.environ = env); returns (code, stdout bytes).
    Same as running the file, minus a new Python start (0.5s+ each on Windows). A crash raises."""
    saved = sys.stdin, sys.stdout, os.environ.copy()
    sys.path.insert(0, str(HOOKS))
    out = io.BytesIO()
    try:
        os.environ.clear()
        os.environ.update(env)
        sys.stdin = io.TextIOWrapper(io.BytesIO(raw), encoding="utf-8")
        sys.stdout = io.TextIOWrapper(out, encoding="utf-8", newline="\n", write_through=True)
        try:
            code = importlib.import_module("workbench_orchestrate_guard").main() or 0
        except SystemExit as exc:
            code = exc.code or 0
        sys.stdout.flush()
        return code, out.getvalue()
    finally:
        sys.stdin, sys.stdout = saved[:2]
        os.environ.clear()
        os.environ.update(saved[2])
        sys.path.remove(str(HOOKS))


class Guard(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        self.root = self.base / "proj"
        self.root.mkdir()
        self.state = self.base / "state"
        self.sid = "sess1"
        self.config = self.base / "config"
        self.config.mkdir()
        (self.config / "mode").write_text("coding\n", encoding="utf-8")

    def run_hook(self, path, sid=None, raw=None, transcript=None, real=False, **env):
        payload = {"session_id": sid or self.sid, "cwd": str(self.root), "tool_name": "Edit",
                   "tool_input": {"file_path": str(self.root / path)}}
        if transcript:
            payload["transcript_path"] = str(transcript)
        full = dict(os.environ, WORKBENCH_STATE_DIR=str(self.state), CLAUDE_PROJECT_DIR=str(self.root),
                    CLAUDE_CONFIG_DIR=str(self.config))
        full.pop("WORKBENCH_DISABLED_HOOKS", None)
        full.update(env)
        data = raw if raw is not None else json.dumps(payload).encode()
        if real:  # a real Python start: the file runs and exits 0
            out = subprocess.run([sys.executable, str(HOOK)], input=data, capture_output=True, env=full, timeout=30)
            self.assertEqual(out.returncode, 0, out.stderr)
            stdout = out.stdout
        else:
            code, stdout = call_hook(data, full)
            self.assertEqual(code, 0)
        return json.loads(stdout)["hookSpecificOutput"] if stdout.strip() else None

    def state_file(self):
        return self.state / ("orch-%s.json" % self.sid)

    def test_default_mode_keeps_only_the_high_risk_trigger(self):
        (self.config / "mode").unlink()
        (self.root / "PLAN.md").write_text("## Owned files\n- a.py\n", encoding="utf-8")
        self.assertIsNone(self.run_hook("other.py"))  # C off
        (self.root / "PLAN.md").unlink()
        for name in ("a.py", "b.py", "c.py"):
            self.assertIsNone(self.run_hook(name, sid="b"))  # B off
        self.assertIsNotNone(self.run_hook("auth/login.py", sid="c"))  # A stays

    def test_high_risk_keeps_denying_with_three_ways_out(self):
        first = self.run_hook("src/payment/charge.py", real=True)
        self.assertEqual(first["permissionDecision"], "deny")
        for text in ("chief-orchestrator", "PLAN.md", "user agrees"):
            self.assertIn(text, first["permissionDecisionReason"])
        for path in ("src/payment/charge.py", "db/migrations/001.sql"):  # no same-turn bypass
            again = self.run_hook(path)
            self.assertEqual(again["permissionDecision"], "deny", path)
            self.assertIn("PLAN.md", again["permissionDecisionReason"])
        self.assertIsNone(self.run_hook("data.json"))  # not a trigger

    def call(self):
        return json.dumps({"message": {"content": [{"type": "tool_use", "name": "Task",
                                                    "input": {"subagent_type": "chief-orchestrator"}}]}}) + "\n"

    def test_orchestrator_must_come_after_the_deny(self):
        t = self.base / "t.jsonl"
        t.write_text('{"x": 1}\n', encoding="utf-8")
        self.assertEqual(self.run_hook("auth/x.py", transcript=t)["permissionDecision"], "deny")
        self.assertGreater(json.loads(self.state_file().read_text())["denied_offset"], 0)
        self.assertIsNotNone(self.run_hook("auth/x.py", transcript=t))
        with open(t, "a", encoding="utf-8") as f:
            f.write(self.call())
        self.assertIsNone(self.run_hook("auth/x.py", transcript=t))
        self.assertTrue(json.loads(self.state_file().read_text())["approved"])

    def test_arm_offset_from_router_needs_a_later_call(self):
        t = self.base / "t.jsonl"
        t.write_text(self.call(), encoding="utf-8")
        self.state.mkdir()
        self.state_file().write_text(json.dumps({"arm_offset": t.stat().st_size}), encoding="utf-8")
        self.assertEqual(self.run_hook("auth/x.py", transcript=t)["permissionDecision"], "deny")
        t.write_text(t.read_text(encoding="utf-8") + self.call(), encoding="utf-8")
        self.assertIsNone(self.run_hook("auth/x.py", transcript=t))

    def test_offsets_are_absolute_beyond_the_tail(self):
        t = self.base / "t.jsonl"
        t.write_text(self.call() + "x" * 500000 + "\n", encoding="utf-8")
        self.state.mkdir()
        self.state_file().write_text(json.dumps({"arm_offset": 100}), encoding="utf-8")
        self.assertIsNotNone(self.run_hook("auth/x.py", transcript=t))  # the call is outside the tail
        with open(t, "a", encoding="utf-8") as f:
            f.write(self.call())
        self.assertIsNone(self.run_hook("auth/x.py", transcript=t))

    def test_subagent_edit_allowed_only_after_an_orchestrator_ran(self):
        t = self.base / "t.jsonl"
        t.write_text('{"x": 1}\n', encoding="utf-8")
        data = {"session_id": self.sid, "cwd": str(self.root), "agent_id": "ag1", "transcript_path": str(t),
                "tool_input": {"file_path": str(self.root / "auth/x.py")}}
        env = dict(os.environ, WORKBENCH_STATE_DIR=str(self.state), CLAUDE_PROJECT_DIR=str(self.root))
        run = lambda: call_hook(json.dumps(data).encode(), env)[1].strip()
        self.assertTrue(run())
        t.write_text(self.call(), encoding="utf-8")
        self.state_file().write_text(json.dumps({"denied_offset": 10 ** 6}), encoding="utf-8")  # call is "before" it
        self.assertTrue(run())  # a subagent only counts an orchestrator call after the marks
        self.state_file().write_text(json.dumps({"denied_offset": 0}), encoding="utf-8")
        t.write_text("x\n" + self.call(), encoding="utf-8")
        self.assertEqual(run(), b"")
        self.state_file().write_text(json.dumps({"denied_offset": 10 ** 6}), encoding="utf-8")
        del data["agent_id"]
        self.assertTrue(run())

    def test_subagent_deny_keeps_denied_offset_and_old_call_still_denies_main(self):
        sub = self.base / "proj-t" / self.sid / "subagents"
        sub.mkdir(parents=True)
        t = sub / "agent-1.jsonl"
        t.write_text("x\n" * 10, encoding="utf-8")
        data = {"session_id": self.sid, "cwd": str(self.root), "agent_id": "ag1", "transcript_path": str(t),
                "tool_input": {"file_path": str(self.root / "auth/x.py")}}
        env = dict(os.environ, WORKBENCH_STATE_DIR=str(self.state), CLAUDE_PROJECT_DIR=str(self.root))
        main = self.base / "main.jsonl"
        main.write_text(self.call(), encoding="utf-8")
        self.state.mkdir()
        self.state_file().write_text(json.dumps({"denied_offset": main.stat().st_size}), encoding="utf-8")
        out = call_hook(json.dumps(data).encode(), env)[1]
        self.assertTrue(out.strip())
        self.assertEqual(json.loads(self.state_file().read_text())["denied_offset"], main.stat().st_size)
        self.assertEqual(self.run_hook("auth/x.py", transcript=main)["permissionDecision"], "deny")

    def test_subagent_transcript_looks_in_the_parent_session(self):
        sub = self.base / "proj-t" / self.sid / "subagents"
        sub.mkdir(parents=True)
        t = sub / "agent-1.jsonl"
        t.write_text('{"x": 1}\n', encoding="utf-8")
        parent = sub.parent.with_name(self.sid + ".jsonl")
        data = {"session_id": self.sid, "cwd": str(self.root), "agent_id": "ag1", "transcript_path": str(t),
                "tool_input": {"file_path": str(self.root / "auth/x.py")}}
        env = dict(os.environ, WORKBENCH_STATE_DIR=str(self.state), CLAUDE_PROJECT_DIR=str(self.root))
        run = lambda: call_hook(json.dumps(data).encode(), env)[1].strip()
        self.assertTrue(run())  # no parent transcript: denied
        self.state.mkdir(exist_ok=True)
        parent.write_text(self.call(), encoding="utf-8")
        self.state_file().write_text(json.dumps({"arm_offset": 10 ** 6}), encoding="utf-8")
        self.assertTrue(run())  # orchestrator call before the arm offset: denied
        self.state_file().write_text(json.dumps({"arm_offset": 0}), encoding="utf-8")
        parent.write_text("x\n" + self.call(), encoding="utf-8")
        self.assertEqual(run(), b"")
        self.assertTrue(json.loads(self.state_file().read_text())["approved"])

    def test_risk_matches_words_not_substrings(self):
        for path in ("src/author.py", "src/reorder_utils.py", "src/sessionless.py", "src/ordering.py"):
            self.assertIsNone(self.run_hook(path, sid="w-" + Path(path).stem), path)
        self.assertIsNotNone(self.run_hook("src/AuthService.ts", sid="camel"))
        self.assertIsNotNone(self.run_hook("setup/hooks/workbench_guard.py", sid="pg"))

    def test_three_files_keep_denying(self):
        self.assertIsNone(self.run_hook("a.py"))
        self.assertIsNone(self.run_hook("b.py"))
        self.assertIsNone(self.run_hook("a.py"))  # same file does not count twice
        self.assertEqual(self.run_hook("c.py")["permissionDecision"], "deny")
        self.assertEqual(self.run_hook("d.py")["permissionDecision"], "deny")
        self.assertEqual(self.run_hook("c.py")["permissionDecision"], "deny")

    def test_non_code_and_tests_do_not_count(self):
        for name in ("README.md", "a.json", "logo.png", "tests/test_a.py", "x.test.ts", "notes.txt", "PLAN.md"):
            self.assertIsNone(self.run_hook(name), name)
        self.assertIsNone(self.run_hook("a.py"))
        self.assertIsNone(self.run_hook("b.py"))

    def test_exempt_files_even_when_risky(self):
        for name in ("auth/PLAN.md", "payment/PROGRESS.md", "SESSION_NOTES.md", "tests/test_payment.py", "auth.test.ts"):
            self.assertIsNone(self.run_hook(name), name)

    def test_plan_md_allows_and_approves(self):
        (self.root / "PLAN.md").write_text("plan", encoding="utf-8")
        self.assertIsNone(self.run_hook("auth/login.py"))
        self.assertTrue(json.loads(self.state_file().read_text())["approved"])

    def test_plan_written_after_the_stop_is_held_until_the_user_answers(self):
        self.assertIn("chief-orchestrator", self.run_hook("auth/login.py")["permissionDecisionReason"])
        self.assertIsInstance(json.loads(self.state_file().read_text())["denied_at"], float)
        (self.root / "PLAN.md").write_text("plan", encoding="utf-8")
        why = self.run_hook("auth/login.py")["permissionDecisionReason"]
        self.assertEqual(why, "PLAN.md was just written after the stop. Show the plan to the user in plain language "
                              "and wait for their OK before editing code.")
        self.assertFalse(json.loads(self.state_file().read_text()).get("approved"))
        self.assertIsNotNone(self.run_hook("auth/login.py"))  # still held
        for name in ("PLAN.md", "tests/test_a.py", "PROGRESS.md"):
            self.assertIsNone(self.run_hook(name))
        state = json.loads(self.state_file().read_text())  # the router clears pending on the next prompt
        self.assertTrue(state["pending"])  # a fresh-plan deny re-arms pending for the next "yes"
        state.update(pending=False, last_user_prompt_at=time.time() + 10)  # a non-yes prompt: still not approved
        self.state_file().write_text(json.dumps(state))
        self.assertIn("PLAN.md was just written", self.run_hook("auth/login.py")["permissionDecisionReason"])
        sys.path.insert(0, str(HOOKS))
        import workbench_router as router
        self.assertTrue(router.reset_turn(str(self.state), self.sid, "응"))  # only the user's yes approves
        self.assertIsNone(self.run_hook("auth/login.py"))
        self.assertTrue(json.loads(self.state_file().read_text())["approved"])

    def test_plan_written_after_a_new_user_prompt_is_held_until_next_prompt(self):
        sys.path.insert(0, str(HOOKS))
        import workbench_router as router
        self.assertIsNotNone(self.run_hook("auth.py"))
        router.reset_turn(str(self.state), self.sid, "계획부터 써줘")  # clears pending, as every prompt does
        self.assertIsInstance(json.loads(self.state_file().read_text())["last_user_prompt_at"], float)
        (self.root / "PLAN.md").write_text("plan", encoding="utf-8")
        why = self.run_hook("auth.py")["permissionDecisionReason"]
        self.assertIn("PLAN.md was just written", why)
        self.assertFalse(json.loads(self.state_file().read_text()).get("approved"))
        state = json.loads(self.state_file().read_text())  # a later user prompt (seconds after the plan)
        state.update(pending=False, last_user_prompt_at=state["last_user_prompt_at"] + 10)  # the router's reset
        self.state_file().write_text(json.dumps(state))
        self.assertIn("PLAN.md was just written", self.run_hook("auth.py")["permissionDecisionReason"])  # a no is no OK
        self.assertTrue(router.reset_turn(str(self.state), self.sid, "응"))
        self.assertIsNone(self.run_hook("auth.py"))
        self.assertTrue(json.loads(self.state_file().read_text())["approved"])

    def test_fresh_plan_rearms_pending_after_router_cleared_it(self):
        self.run_hook("auth.py")
        state = json.loads(self.state_file().read_text())
        state.update(pending=False, last_user_prompt_at=time.time() - 5)  # revision turn: router cleared pending
        self.state_file().write_text(json.dumps(state))
        (self.root / "PLAN.md").write_text("plan v2", encoding="utf-8")
        self.assertIn("PLAN.md was just written", self.run_hook("auth.py")["permissionDecisionReason"])
        self.assertIs(json.loads(self.state_file().read_text())["pending"], True)

    def test_plan_after_arm_without_any_deny_is_fresh(self):
        self.state.mkdir()
        self.state_file().write_text(json.dumps({"arm_offset": 0, "armed_at": time.time(), "turn_files": []}))
        (self.root / "PLAN.md").write_text("plan", encoding="utf-8")
        self.assertIn("PLAN.md was just written", self.run_hook("auth.py")["permissionDecisionReason"])
        self.assertIs(json.loads(self.state_file().read_text())["pending"], True)

    def test_plan_older_than_arm_passes(self):
        plan = self.root / "PLAN.md"
        plan.write_text("plan", encoding="utf-8")
        old = time.time() - 3600
        os.utime(plan, (old, old))
        self.state.mkdir()
        self.state_file().write_text(json.dumps({"arm_offset": 0, "armed_at": time.time(), "turn_files": []}))
        self.assertIsNone(self.run_hook("auth.py"))

    def test_plan_written_after_the_stop_passes_once_user_approved(self):
        self.run_hook("auth/login.py")
        (self.root / "PLAN.md").write_text("plan", encoding="utf-8")
        self.assertIsNotNone(self.run_hook("auth/login.py"))
        state = json.loads(self.state_file().read_text())
        state.update(approved=True, pending=False)
        self.state_file().write_text(json.dumps(state))
        self.assertIsNone(self.run_hook("auth/login.py"))

    def test_plan_older_than_the_stop_passes(self):
        plan = self.root / "PLAN.md"
        plan.write_text("plan", encoding="utf-8")
        old = time.time() - 3600
        os.utime(plan, (old, old))
        self.state.mkdir()
        self.state_file().write_text(json.dumps({"pending": True, "denied": ["A"], "denied_at": time.time()}))
        self.assertIsNone(self.run_hook("auth/login.py"))
        self.assertTrue(json.loads(self.state_file().read_text())["approved"])

    def test_state_update_is_locked(self):
        self.assertIn("with locked(", HOOK.read_text(encoding="utf-8"))

    def test_plan_md_at_git_root(self):
        (self.root / ".git").mkdir()
        (self.root / "PLAN.md").write_text("plan", encoding="utf-8")
        sub = self.root / "pkg"
        sub.mkdir()
        payload = {"session_id": "g", "cwd": str(sub), "tool_input": {"file_path": str(sub / "auth.py")}}
        env = dict(os.environ, WORKBENCH_STATE_DIR=str(self.state), CLAUDE_PROJECT_DIR=str(sub))
        code, out = call_hook(json.dumps(payload).encode(), env)
        self.assertEqual(code, 0)
        self.assertEqual(out.strip(), b"")

    def test_approval_in_state_allows(self):
        self.state.mkdir()
        self.state_file().write_text(json.dumps({"approved": True}), encoding="utf-8")
        self.assertIsNone(self.run_hook("auth/login.py"))
        for name in ("a.py", "b.py", "c.py"):
            self.assertIsNone(self.run_hook(name))

    def test_orchestrator_in_transcript_allows(self):
        transcript = self.base / "t.jsonl"
        transcript.write_text(json.dumps({"x": "y" * 50}) + "\n" + json.dumps(
            {"message": {"content": [{"type": "tool_use", "name": "Task",
                                      "input": {"subagent_type": "chief-orchestrator"}}]}}) + "\n", encoding="utf-8")
        self.assertIsNone(self.run_hook("auth/login.py", transcript=transcript))
        self.assertTrue(json.loads(self.state_file().read_text())["approved"])

    def test_unrelated_transcript_still_denies(self):
        transcript = self.base / "t.jsonl"
        transcript.write_text('{"subagent_type": "scout"}\n', encoding="utf-8")
        self.assertIsNotNone(self.run_hook("auth/login.py", transcript=transcript))
        self.assertIsNone(self.run_hook("x.py", transcript=self.base / "missing.jsonl"))

    def test_missing_transcript_still_denies(self):
        out = self.run_hook("auth/login.py", transcript=self.base / "missing.jsonl")
        self.assertEqual(out["permissionDecision"], "deny")

    def test_plan_md_in_home_does_not_count(self):
        home = self.base / "home"
        (home / "proj").mkdir(parents=True)
        (home / "PLAN.md").write_text("plan", encoding="utf-8")
        self.root = home / "proj"
        out = self.run_hook("auth/login.py", HOME=str(home), USERPROFILE=str(home))
        self.assertEqual(out["permissionDecision"], "deny")

    def test_state_written_atomically(self):
        self.run_hook("a.py")
        self.assertEqual([p.name for p in self.state.iterdir()], [self.state_file().name])

    def test_single_ordinary_file_passes(self):
        self.assertIsNone(self.run_hook("src/util.py"))

    def test_disabled(self):
        for off in ("orchestrate", "all", "scope orchestrate"):
            self.assertIsNone(self.run_hook("auth/login.py", WORKBENCH_DISABLED_HOOKS=off))

    def test_fail_open(self):
        for raw in (b"not json", b"[]", b"", b'{"tool_input": 5}'):
            self.assertIsNone(self.run_hook("auth.py", raw=raw))
        self.assertIsNone(self.run_hook("auth.py", sid="///"))  # no usable session key
        blocker = self.base / "blocker"
        blocker.write_text("file, not a folder", encoding="utf-8")
        # state cannot be saved: the computed deny still stands
        self.assertEqual(self.run_hook("auth.py", WORKBENCH_STATE_DIR=str(blocker / "sub"))["permissionDecision"], "deny")


def _hit(args):
    """Process worker: one edit of a distinct code file against a shared state dir."""
    base, name = args
    sys.path.insert(0, str(HOOKS))
    os.environ.update(WORKBENCH_STATE_DIR=base + "/state", CLAUDE_PROJECT_DIR=base + "/proj")
    import workbench_orchestrate_guard as g
    g.check({"session_id": "par", "cwd": base + "/proj", "tool_input": {"file_path": base + "/proj/" + name}})


class Audited(unittest.TestCase):
    def setUp(self):
        sys.path.insert(0, str(HOOKS))
        import workbench_orchestrate_guard as g
        self.g = g
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        (self.base / "proj").mkdir()
        (self.base / "mode").write_text("coding\n", encoding="utf-8")
        patch = unittest.mock.patch.dict(os.environ, WORKBENCH_STATE_DIR=str(self.base / "state"),
                                         CLAUDE_PROJECT_DIR=str(self.base / "proj"), CLAUDE_CONFIG_DIR=str(self.base))
        patch.start()
        self.addCleanup(patch.stop)

    def edit(self, path, **extra):
        data = {"session_id": "s1", "cwd": str(self.base / "proj"), "tool_input": {"file_path": str(self.base / "proj" / path)}}
        data.update(extra)
        return self.g.check(data)

    def files(self, sid="s1"):
        return json.loads((self.base / "state" / ("orch-%s.json" % sid)).read_text())["turn_files"]

    def test_parallel_edits_are_all_counted(self):
        import multiprocessing
        names = ["f%d.py" % i for i in range(8)]
        with multiprocessing.Pool(4) as pool:
            pool.map(_hit, [(str(self.base), n) for n in names])
        self.assertEqual(len(self.files("par")), 8)

    def test_failed_save_still_denies(self):
        import workbench_state
        with unittest.mock.patch.object(workbench_state, "write_json_atomic", return_value=False):
            self.assertIn("high-risk", self.edit("src/payment/charge.py"))

    def test_weak_words_only_match_whole_names(self):
        for path in ("OrderSummary.tsx", "useSession.ts", "sortOrder.js", "LoginButton.tsx", "config/schema.json",
                     "setup/hooks/workbench_session.py"):
            self.assertIsNone(self.edit(path, session_id="w" + path), path)
        for path in ("src/auth/login.py", "payment/x.py", "orders/list.py", "session.py"):
            self.assertIsNotNone(self.edit(path, session_id="v" + path), path)

    def test_implementer_after_dispatch_skips_the_third_file_rule(self):
        parent = self.base / "proj-s" / "sid.jsonl"
        parent.parent.mkdir()
        sub = parent.parent / "sid" / "subagents" / "agent-x.jsonl"
        sub.parent.mkdir(parents=True)
        sub.write_text("{}\n", encoding="utf-8")
        parent.write_text(json.dumps({"input": {"subagent_type": "implementer"}}) + "\n", encoding="utf-8")
        extra = {"agent_id": "a1", "transcript_path": str(sub)}
        for n in "abc":
            self.assertIsNone(self.edit(n + ".py", **extra), n)
        self.assertIsNotNone(self.edit("auth/z.py", **extra))  # trigger A still applies
        parent.write_text("{}\n", encoding="utf-8")  # no dispatch: the 3rd file is denied
        for n in "abc":
            out = self.edit(n + ".py", session_id="s3", **extra)
        self.assertIsNotNone(out)


class MissingOwnershipModule(unittest.TestCase):
    def test_trigger_a_still_denies_and_c_is_off(self):
        import shutil
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp).resolve()
            shutil.copytree(HOOKS, base / "hooks", ignore=shutil.ignore_patterns("__pycache__", "workbench_ownership.py"))
            (base / "cfg").mkdir()
            (base / "cfg" / "mode").write_text("coding\n", encoding="utf-8")
            (base / "PLAN.md").write_text("## Owned files\n- a.py\n", encoding="utf-8")
            env = dict(os.environ, CLAUDE_CONFIG_DIR=str(base / "cfg"), WORKBENCH_STATE_DIR=str(base / "state"),
                       CLAUDE_PROJECT_DIR=str(base))
            env.pop("WORKBENCH_DISABLED_HOOKS", None)
            out = {}
            for name in ("other.py", "auth.py"):
                raw = json.dumps({"session_id": "m", "cwd": str(base), "tool_input": {"file_path": str(base / name)}})
                out[name] = subprocess.run([sys.executable, str(base / "hooks" / "workbench_orchestrate_guard.py")],
                                           input=raw.encode(), capture_output=True, timeout=60, env=env).stdout
            self.assertEqual(out["other.py"].strip(), b"")
            # auth.py: PLAN.md exists, so A is satisfied; without it A must deny
            (base / "PLAN.md").unlink()
            raw = json.dumps({"session_id": "n", "cwd": str(base), "tool_input": {"file_path": str(base / "auth.py")}})
            run = subprocess.run([sys.executable, str(base / "hooks" / "workbench_orchestrate_guard.py")],
                                 input=raw.encode(), capture_output=True, timeout=60, env=env)
            self.assertIn(b"high-risk area", run.stdout)


if __name__ == "__main__":
    unittest.main()
