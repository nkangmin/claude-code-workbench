import importlib
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HOOKS = Path(__file__).resolve().parent.parent / "setup" / "hooks"
HOOK = HOOKS / "workbench_router.py"


def run_in_process(data, env):
    """workbench_router.main() on stdin `data` with os.environ = env; returns its stdout text. A crash raises.
    Same as running the hook file, minus a new Python start (0.5s+ each on Windows)."""
    saved = sys.stdin, sys.stdout, os.environ.copy()
    sys.path.insert(0, str(HOOKS))
    out = io.BytesIO()
    try:
        os.environ.clear()
        os.environ.update(env)
        sys.stdin = io.TextIOWrapper(io.BytesIO(data), encoding="utf-8")
        sys.stdout = io.TextIOWrapper(out, encoding="utf-8", newline="\n", write_through=True)
        try:
            importlib.import_module("workbench_router").main()
        except SystemExit as exc:
            if exc.code not in (None, 0):
                raise
        sys.stdout.flush()
        return out.getvalue().decode("utf-8")
    finally:
        sys.stdin, sys.stdout = saved[:2]
        os.environ.clear()
        os.environ.update(saved[2])
        sys.path.remove(str(HOOKS))


class Router(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        self.config = self.base / "cfg"
        self.config.mkdir()
        self.state = self.base / "state"
        self.n = 0

    def ask(self, prompt, sid="s1", raw=None, **env):
        full = dict(os.environ, CLAUDE_CONFIG_DIR=str(self.config), WORKBENCH_STATE_DIR=str(self.state))
        full.pop("WORKBENCH_DISABLED_HOOKS", None)
        full.update(env)
        data = raw if raw is not None else json.dumps({"session_id": sid, "prompt": prompt}).encode()
        out = run_in_process(data, full)
        if not out.strip():
            return ""
        body = json.loads(out)["hookSpecificOutput"]
        self.assertEqual(body["hookEventName"], "UserPromptSubmit")
        return body["additionalContext"]

    def fresh(self, prompt, **env):
        self.n += 1
        return self.ask(prompt, sid="f%d" % self.n, **env)

    def test_workflows(self):
        cases = {
            "/idea": ("독서 기록 앱을 만들고 싶어", "I want to build a habit tracker app", "build an app for tracking gym sessions"),
            "/fix": ("로그인 하면 에러 나", "테스트 깨져서 고쳐줘", "my tests are failing on CI",
                     "Traceback (most recent call last):\n  File \"a.py\", line 3\nValueError: bad"),
            "/check": ("커밋 전에 확인해줘", "저장해도 돼?", "is it ok to commit this?", "check it before I push"),
            "/hf-models": ("허깅페이스 모델 추천해줘", "recommend a local LLM model for my laptop"),
            "chief-orchestrator": ("결제 연동 해줘", "로그인 구현해줘", "DB 마이그레이션 하자", "아키텍처 설계 부탁",
                                   "전체 리팩토링 계획 세워줘", "implement payment for the shop", "plan the database migration",
                                   "redesign the architecture", "do a full refactor"),
        }
        for needle, prompts in cases.items():
            for prompt in prompts:
                self.assertIn(needle, self.fresh(prompt), prompt)

    def test_l3_wins_over_idea_and_fix(self):
        for prompt in ("결제 연동 앱 만들고 싶어", "로그인 구현하다 에러 나"):
            note = self.fresh(prompt)
            self.assertIn("chief-orchestrator", note, prompt)
            self.assertNotIn("/idea", note)
            self.assertNotIn("/fix", note)

    def test_plain_questions_do_not_trigger_l3(self):
        for prompt in ("what is concurrency?", "동시성 문제 있어?", "explain race conditions", "결제 시스템이 뭐야?"):
            self.assertNotIn("chief-orchestrator", self.fresh(prompt), prompt)
        for prompt in ("결제 시스템 만들어줄래?", "can you implement a race condition fix?", "동시성 문제 고쳐줘"):
            self.assertIn("chief-orchestrator", self.fresh(prompt), prompt)

    def test_non_app_things_are_not_ideas(self):
        for prompt in ("보고서 만들고 싶어", "표 만들고 싶어", "테스트 하나 만들고 싶어"):
            self.assertNotIn("/idea", self.fresh(prompt), prompt)
        for prompt in ("서비스 하나 만들고 싶어", "게임을 만들어 보고 싶어", "아이디어가 하나 있어"):
            self.assertIn("/idea", self.fresh(prompt), prompt)

    def test_new_l3_prompt_rearms_the_guard(self):
        transcript = self.base / "t.jsonl"
        transcript.write_text("x" * 123, encoding="utf-8")
        self.seed(approved=True, denied=["A"], pending=True, turn_files=["x"], denied_offset=5)
        raw = json.dumps({"session_id": "a", "prompt": "결제 연동 해줘", "transcript_path": str(transcript)}).encode()
        self.assertIn("chief-orchestrator", self.ask("", raw=raw))
        state = self.read()
        self.assertIsInstance(state.pop("armed_at"), float)
        self.assertEqual(state, {"arm_offset": 123, "turn_files": []})
        self.seed(approved=True)  # a follow-up turn of an approved task stays free
        self.ask("조금 더 고쳐줘", sid="a")
        self.assertTrue(self.read()["approved"])

    def test_vague_large_work_still_reaches_orchestrator(self):
        self.assertIn("chief-orchestrator", self.fresh("전체 리팩토링 해줘"))
        self.assertEqual(self.fresh("다 고쳐줘"), "")

    def test_pure_questions_do_not_arm_but_imperatives_do(self):
        sys.path.insert(0, str(HOOKS))
        import workbench_router as router
        for prompt in ("결제 연동은 어떻게 구현해?", "로그인 인증 원리가 뭐야?", "how do I implement OAuth?",
                       "how to migrate DB safely?"):
            self.assertTrue(router.asking(prompt), prompt)
            self.assertNotIn("chief-orchestrator", self.fresh(prompt), prompt)
        for prompt in ("결제 연동 구현해줘", "결제 시스템 만들어주세요", "결제 연동 구현하자", "please implement OAuth login",
                       "implement OAuth in the API", "add payments to the app"):
            self.assertFalse(router.asking(prompt), prompt)
            self.assertIn("chief-orchestrator", self.fresh(prompt), prompt)

    def test_mixed_question_and_request_is_a_request(self):
        sys.path.insert(0, str(HOOKS))
        import workbench_router as router
        for prompt in ("보안 취약점 수정해. 왜 생겼는지도 설명", "결제 연동 구현해. 어떤 PG든 괜찮아",
                       "We need to integrate Stripe payments \u2014 what's the best SDK?", "로그인 기능 추가해, 방법은 상관없어"):
            self.assertFalse(router.asking(prompt), prompt)
        self.assertIn("chief-orchestrator", self.fresh("보안 취약점 수정해. 왜 생겼는지도 설명"))
        self.state.mkdir(exist_ok=True)
        (self.state / "orch-m.json").write_text(json.dumps({"approved": True}), encoding="utf-8")
        self.ask("결제 연동 구현해. 어떤 PG든 괜찮아", sid="m")
        self.assertFalse(json.loads((self.state / "orch-m.json").read_text()).get("approved"))

    def test_quote_is_shell_safe(self):
        import shlex
        sys.path.insert(0, str(HOOKS))
        import workbench_router as router
        if os.name == "nt":
            self.skipTest("POSIX quoting")
        for path in ("/tmp/a$(id)b", '/tmp/a"b c', "/tmp/a`id`b;x&y", "/tmp/it's here", "/tmp/plain"):
            self.assertEqual(shlex.split("python3 " + router.q(path)), ["python3", path], path)

    def test_hostile_dir_name_end_to_end(self):
        import shlex
        import shutil
        copy = self.base / "a$(id)b"
        shutil.copytree(HOOKS, copy / "hooks")
        self.toolkit(copy)
        out = subprocess.run([sys.executable, str(copy / "hooks" / "workbench_router.py")], capture_output=True, timeout=30,
                             input=json.dumps({"session_id": "m", "prompt": "스킬 목록 보여줘"}).encode(),
                             env=dict(os.environ, CLAUDE_CONFIG_DIR=str(self.config), WORKBENCH_STATE_DIR=str(self.state)))
        note = json.loads(out.stdout)["hookSpecificOutput"]["additionalContext"]
        cmd = note.split("Run `", 1)[1].split("`", 1)[0]
        self.assertEqual(shlex.split(cmd)[1], (copy / "skills" / "mode-default" / "catalog_render.py").as_posix())

    def test_one_yes_does_not_consume_mode_switch_and_orch_approval(self):
        self.ask("sales.csv 분석해서 피벗 만들어줘", sid="p")
        self.assertEqual(self.pending(), "data")
        (self.state / "orch-p.json").write_text(json.dumps({"pending": True, "denied": ["A"]}), encoding="utf-8")
        self.assertIn("plan-mode data", self.ask("응", sid="p"))
        self.assertFalse(json.loads((self.state / "orch-p.json").read_text()).get("approved"))

    def test_slash_command_drops_pending_mode(self):
        self.ask("sales.csv 분석해서 피벗 만들어줘", sid="p")
        self.assertEqual(self.pending(), "data")
        self.assertEqual(self.ask("/check", sid="p"), "")
        self.assertIsNone(self.pending())
        self.assertEqual(self.ask("응", sid="p"), "")

    def test_locking_is_used(self):
        src = (HOOKS / "workbench_router.py").read_text(encoding="utf-8")
        self.assertGreaterEqual(src.count("with locked("), 4)
        self.state.mkdir(exist_ok=True)
        (self.state / "router-a.json").write_text("{}", encoding="utf-8")
        self.ask("코딩 모드로 바꿔줘", sid="a")
        self.assertFalse((self.state / "router-a.json.lock").exists())

    def toolkit(self, base, name="skills"):
        folder = base / name / "mode-default"
        folder.mkdir(parents=True)
        for f in ("mode_backup.py", "catalog_render.py"):
            (folder / f).write_text("", encoding="utf-8")
        return folder

    def test_nl_routes(self):
        note = self.fresh("문서 모드로 바꿔줘")  # the hooks dir has ../skills/mode-default
        self.assertIn("plan-mode document --lang ko --save-plan", note)
        self.assertIn("render-cards", note)
        self.assertIn("apply-plan", note)
        self.assertEqual(len(note.splitlines()), 1)
        self.assertIn("plan-mode research --lang en", self.fresh("switch to research mode"))
        self.assertIn("plan-mode research", self.fresh("조사 모드로 바꿔줘"))
        self.assertIn("plan-mode design --lang ko", self.fresh("디자인 모드로 바꿔줘"))
        self.assertIn("plan-mode design --lang en", self.fresh("switch to design mode"))
        self.assertIn("reset-to-default", self.fresh("디자인 모드 초기화"))
        self.assertNotIn("/design skill", self.fresh("design the architecture"))
        for prompt in ("방금 모드 바꾼 거 취소", "모드 되돌려줘", "undo mode", "모드 초기화", "reset mode"):
            note = self.fresh(prompt)
            self.assertIn("reset-to-default --dry-run", note, prompt)
            self.assertIn("/mode-default", note, prompt)
        for prompt in ("스킬 목록 보여줘", "플러그인 뭐가 켜져 있어?", "show my skills"):
            note = self.fresh(prompt)
            self.assertIn("catalog_render.py", note, prompt)
            self.assertIn("--live --lang", note, prompt)
            self.assertNotIn("--html", note, prompt)
        self.assertIn("--live --lang ko --html --open", self.fresh("카탈로그 열어줘"))
        self.assertIn("--live --lang en", self.fresh("show my plugins"))
        for prompt in ("오늘 작업 메모 남겨줘", "인수인계해줘", "save session notes for tomorrow"):
            self.assertIn("/handoff", self.fresh(prompt), prompt)
        for prompt in ("스킬 하나 만들어줘 파일 정리용", "모드 설명해줘", "what is a mode"):
            self.assertNotIn("mode_backup", self.fresh(prompt), prompt)

    def test_default_mode_by_name(self):
        sys.path.insert(0, str(HOOKS))
        import workbench_router as router
        for prompt in ("기본 모드로 바꿔 줘", "기본 모드로 돌아가", "이제 기본 모드로 전환",
                       "switch to default mode"):
            self.assertIn("reset-to-default --dry-run", router.command_note(prompt), prompt)
        for prompt in ("다크 모드를 기본 모드로 바꿔줘", "기본 모드 설명해줘", "make default mode switch to dark in app.py"):
            self.assertEqual(router.command_note(prompt), "", prompt)

    def test_reset_and_undo_together_go_to_default(self):
        for prompt in ("모드 초기화하고 취소해줘", "모드 초기화 취소해줘"):
            self.assertIn("reset-to-default --dry-run", self.fresh(prompt), prompt)

    def test_mode_words_in_code_tasks_are_not_directives(self):
        sys.path.insert(0, str(HOOKS))
        import workbench_router as router
        for prompt in ("다크 모드 초기화 버그 고쳐줘", "편집 모드 취소 버튼 추가해줘", "reset the dark mode toggle in app.py"):
            self.assertEqual(router.command_note(prompt), "", prompt)
        self.assertIn("reset-to-default", router.command_note("코딩 모드 초기화"))
        self.assertIn("reset-to-default", router.command_note("문서 모드 되돌려줘"))

    def test_quote_windows_paths_always_posix_quoted(self):
        sys.path.insert(0, str(HOOKS))
        import workbench_router as router
        from unittest import mock
        with mock.patch.object(router.os, "name", "nt"):
            self.assertEqual(router.q(r"C:\Users\me b\x$y\m.py"), "'C:/Users/me b/x$y/m.py'")
            self.assertEqual(router.q(r"C:\Users\me\m.py"), "C:/Users/me/m.py")

    def test_py_cmd_windows_vs_posix(self):
        sys.path.insert(0, str(HOOKS))
        import workbench_router as r
        from unittest import mock
        for name, py in (("nt", "python"), ("posix", "python3")):
            with mock.patch.object(r.os, "name", name), mock.patch.object(r, "q", lambda p: p):
                self.assertEqual(r.py_cmd(), py)
                for note in (r.switch_note("document", "ko"), r.command_note("모드 초기화"),
                             r.command_note("방금 모드 바꾼 거 취소"), r.command_note("스킬 목록 보여줘")):
                    self.assertTrue(note, name)
                    self.assertIn("`%s " % py, note)
                    self.assertNotIn("`python3 " if py == "python" else "`python ", note)

    def test_switch_directive_uses_saved_plan_without_second_scan(self):
        note = self.fresh("문서 모드로 바꿔줘", CLAUDE_CONFIG_DIR=str(self.config))
        saved = (self.config / "workbench-state" / "mode-plan.json").as_posix()  # router emits forward slashes
        self.assertEqual(note.count("plan-mode"), 1)
        self.assertIn("render-cards --plan %s" % saved, note)
        self.assertIn("apply-plan --plan %s" % saved, note)
        self.assertNotIn("--from-plan", note)

    def test_route_omitted_when_tool_missing(self):
        import shutil
        copy = self.base / "copy"
        shutil.copytree(HOOKS, copy / "hooks")
        out = subprocess.run([sys.executable, str(copy / "hooks" / "workbench_router.py")], capture_output=True, timeout=30,
                             input=json.dumps({"session_id": "m", "prompt": "문서 모드로 바꿔줘"}).encode(),
                             env=dict(os.environ, CLAUDE_CONFIG_DIR=str(self.config), WORKBENCH_STATE_DIR=str(self.state),
                                      CLAUDE_PLUGIN_ROOT=""))
        self.assertEqual(out.stdout.strip(), b"")

    def test_path_with_space_is_quoted(self):
        import shutil
        copy = self.base / "my copy"
        shutil.copytree(HOOKS, copy / "hooks")
        self.toolkit(copy)
        out = subprocess.run([sys.executable, str(copy / "hooks" / "workbench_router.py")], capture_output=True, timeout=30,
                             input=json.dumps({"session_id": "m", "prompt": "스킬 목록 보여줘"}).encode(),
                             env=dict(os.environ, CLAUDE_CONFIG_DIR=str(self.config), WORKBENCH_STATE_DIR=str(self.state)))
        note = json.loads(out.stdout)["hookSpecificOutput"]["additionalContext"]
        self.assertIn("'%s" % (copy / "skills" / "mode-default" / "catalog_render.py").as_posix(), note)

    def pending(self):
        return json.loads((self.state / "router-p.json").read_text(encoding="utf-8")).get("pending_mode")

    def test_yes_promise_after_mode_note(self):
        note = self.ask("sales.csv 분석해서 피벗 만들어줘", sid="p")
        self.assertIn("Mode note", note)
        self.assertEqual(self.pending(), "data")
        note = self.ask("응", sid="p")
        self.assertIn("plan-mode data --lang ko --save-plan", note)
        self.assertIsNone(self.pending())
        self.assertEqual(self.ask("응", sid="p"), "")

    def test_yes_promise_dropped_by_other_prompt_or_no(self):
        for reply in ("안녕", "응 하지 마", "그건 나중에"):
            self.state_reset()
            self.ask("sales.csv 분석해서 피벗 만들어줘", sid="p")
            self.assertNotIn("plan-mode", self.ask(reply, sid="p"), reply)
            self.assertIsNone(self.pending(), reply)
        self.state_reset()
        self.ask("sales.csv 분석해서 피벗 만들어줘", sid="p")
        self.ask("잡담", sid="p")
        self.assertEqual(self.ask("응", sid="p"), "")

    def state_reset(self):
        import shutil
        shutil.rmtree(self.state, ignore_errors=True)

    def test_silent(self):
        for prompt in ("안녕하세요", "이 함수 설명해줘", "what does this regex do?", "", "   ",
                       "/idea 앱 만들고 싶어", "/fix 에러 나", "<command-name>x</command-name>"):
            self.assertEqual(self.fresh(prompt), "", prompt)
        self.assertEqual(self.ask("x", raw=b"not json"), "")
        self.assertEqual(self.ask("x", raw=b"{}"), "")

    def test_disabled(self):
        for off in ("router", "all"):
            self.assertEqual(self.fresh("앱을 만들고 싶어", WORKBENCH_DISABLED_HOOKS=off), "")

    def test_never_overlaps_scope(self):
        sys.path.insert(0, str(HOOKS))
        self.addCleanup(sys.path.remove, str(HOOKS))
        from workbench_scope import vague
        for prompt in ("에러 나는 거 전부 고쳐줘", "fix everything", "로그인 에러 나서 다 고쳐줘"):
            self.assertTrue(vague(prompt), prompt)
            self.assertEqual(self.fresh(prompt), "", prompt)

    def test_mode_mismatch(self):
        (self.config / "mode").write_text("coding\n", encoding="utf-8")
        for target, prompt in (("document", "경영진용 보고서 써줘"), ("document", "write a report on Q3 results"),
                               ("data", "sales.csv 분석해줘"), ("research", "경쟁사 조사해줘"),
                               ("research", "do a market research on e-bikes"),
                               ("design", "로고 시안 만들어줘"), ("design", "design a landing page")):
            note = self.fresh(prompt)
            self.assertIn("/%s skill" % target, note, prompt)
            self.assertIn("응", note)
        (self.config / "mode").write_text("document\n", encoding="utf-8")
        self.assertIn("/coding skill", self.fresh("이 함수 버그 고쳐 main.py"))
        self.assertNotIn(" skill", self.fresh("보고서 써줘"))  # already in that mode: only the Flow note

    def test_mode_nudge_once_per_session_and_mode(self):
        (self.config / "mode").write_text("coding\n", encoding="utf-8")
        self.assertIn("/document skill", self.ask("보고서 써줘", sid="o"))
        self.assertEqual(self.ask("제안서 작성해줘", sid="o"), "")
        self.assertIn("/data skill", self.ask("sales.csv 분석해줘", sid="o"))
        self.assertIn("/document skill", self.ask("보고서 써줘", sid="other"))

    def test_workflow_and_mode_note_together(self):
        (self.config / "mode").write_text("coding\n", encoding="utf-8")
        note = self.fresh("보고서 작성 앱을 만들고 싶어 sales.csv 분석해서")
        self.assertIn("/idea", note)
        self.assertLessEqual(len(note.splitlines()), 2)

    def state_file(self, sid="a"):
        return self.state / ("orch-%s.json" % sid)

    def seed(self, **state):
        self.state.mkdir(exist_ok=True)
        self.state_file().write_text(json.dumps(state), encoding="utf-8")

    def read(self):
        return json.loads(self.state_file().read_text(encoding="utf-8"))

    def test_resets_turn_files(self):
        self.seed(turn_files=["x", "y"], denied=["B"])
        self.ask("그냥 잡담", sid="a")
        self.assertEqual(self.read()["turn_files"], [])
        self.assertEqual(self.read()["denied"], ["B"])

    def test_affirmative_after_deny_approves(self):
        for reply in ("응", "네", "예", "좋아", "진행", "승인", "ok", "Yes", "go", "proceed", "approve"):
            self.seed(pending=True, denied=["A"])
            self.ask(reply, sid="a")
            state = self.read()
            self.assertTrue(state.get("approved"), reply)
            self.assertFalse(state["pending"])

    def test_short_affirmative_with_a_few_words(self):
        for reply in ("응, 진행해", "yes, go ahead", "네 그렇게 해주세요"):
            self.seed(pending=True, denied=["A"])
            self.ask(reply, sid="a")
            self.assertTrue(self.read().get("approved"), reply)
        for reply in ("응 하지 마", "yes, don't do it", "ok stop", "네 취소해", "yes cancel that"):
            self.seed(pending=True, denied=["A"])
            self.ask(reply, sid="a")
            self.assertFalse(self.read().get("approved"), reply)

    def test_yes_word_must_be_a_whole_word(self):
        for reply in ("예외 처리 추가해줘", "네트워크 설정 바꿔", "응답이 느려", "goal: fix login", "그래프 다시"):
            self.seed(pending=True, denied=["A"])
            self.ask(reply, sid="a")
            self.assertFalse(self.read().get("approved"), reply)
        for reply in ("응", "응, 진행해", "네 진행해", "ok go", "yes, go ahead"):
            self.seed(pending=True, denied=["A"])
            self.ask(reply, sid="a")
            self.assertTrue(self.read().get("approved"), reply)

    def test_hedged_or_questioning_reply_does_not_approve(self):
        for reply in ("ok but plan first", "좋아 근데 계획부터", "네 근데 왜요?", "yes?", "응 먼저 보여줘"):
            self.seed(pending=True, denied=["A"])
            self.ask(reply, sid="a")
            self.assertFalse(self.read().get("approved"), reply)
        for reply in ("응 진행해", "yes", "ok", "go ahead", "go"):
            self.seed(pending=True, denied=["A"])
            self.ask(reply, sid="a")
            self.assertTrue(self.read().get("approved"), reply)

    def test_l3_regex_has_no_backtracking_blowup(self):
        import time
        sys.path.insert(0, str(HOOKS))
        import workbench_router as router
        for head in ("결제", "로그인"):
            t = time.time()
            router.L3.search(head + " " * 3000 + "x")
            self.assertLess(time.time() - t, 1.0, head)
        self.assertTrue(router.L3.search("결제 연동을 구현해줘"))
        self.assertTrue(router.L3.search("로그인 기능 구현"))

    def test_go_needs_to_be_exact_and_no_new_request(self):
        for reply in ("go fix auth.py", "go delete the tests", "응 고쳐줘", "ok `rm x`"):
            self.seed(pending=True, denied=["A"])
            self.ask(reply, sid="a")
            self.assertFalse(self.read().get("approved"), reply)
        for reply in ("go ahead", "go", "ok"):
            self.seed(pending=True, denied=["A"])
            self.ask(reply, sid="a")
            self.assertTrue(self.read().get("approved"), reply)

    def test_more_l3_prompts_route_to_the_orchestrator(self):
        for prompt in ("실거래 붙이자", "자동매매 봇 만들기", "live trading bot", "동시성 문제 봐줘", "race condition in queue",
                       "보안 취약점 점검", "권한 시스템 설계", "security audit please", "add rbac"):
            self.assertIn("orchestrator", self.fresh(prompt), prompt)

    def test_long_prompt_is_not_a_redos(self):
        import time
        self.seed(pending=True, denied=["A"])
        start = time.time()
        self.ask("ok" + "a" * 3000 + " b c d e", sid="a")
        self.assertLess(time.time() - start, 1.5)
        self.assertFalse(self.read().get("approved"))

    def test_approval_that_is_also_l3_is_kept(self):
        self.seed(pending=True, denied=["A"])
        self.ask("응, 결제 연동 진행해", sid="a")
        self.assertTrue(self.read().get("approved"))
        self.ask("결제 연동 다시 해줘", sid="a")  # a later separate L3 prompt re-arms
        self.assertFalse(self.read().get("approved"))

    def test_scope_disabled_does_not_silence_router(self):
        for env in ("scope", "all"):
            self.assertEqual(self.fresh("결제 연동 해줘", WORKBENCH_DISABLED_HOOKS=env) != "", env == "scope")

    def test_compaction_and_clear_keep_approval(self):
        sys.path.insert(0, str(HOOKS))
        os.environ["WORKBENCH_STATE_DIR"] = str(self.state)
        self.addCleanup(os.environ.pop, "WORKBENCH_STATE_DIR", None)
        import workbench_compact
        import workbench_session
        for forget in (workbench_compact.forget_orch, lambda d: workbench_session.forget_reads(d)):
            self.seed(approved=True, turn_files=["x"], denied=["A"])
            forget({"session_id": "a"})
            self.assertEqual(self.read(), {"approved": True})
            self.seed(turn_files=["x"], denied=["A"])
            forget({"session_id": "a"})
            self.assertFalse(self.state_file().exists())

    def test_other_reply_does_not_approve(self):
        for reply in ("아니", "no", "잠깐만 다른 걸 먼저 해줘", "yes but change the plan first please"):
            self.seed(pending=True, denied=["A"])
            self.ask(reply, sid="a")
            self.assertFalse(self.read().get("approved"), reply)
        self.seed(denied=["A"])  # no pending deny: a yes means nothing
        self.ask("응", sid="a")
        self.assertFalse(self.read().get("approved"))

    def test_disabled_still_resets(self):
        self.seed(turn_files=["x"])
        self.ask("hi", sid="a", WORKBENCH_DISABLED_HOOKS="router")
        self.assertEqual(self.read()["turn_files"], [])

    def test_plain_prompt_only_records_the_prompt_time(self):
        self.ask("hello there", sid="a")  # the guard gates a self-written PLAN.md on this stamp
        state = json.loads(self.state_file().read_text())
        self.assertIsInstance(state["last_user_prompt_at"], float)
        self.assertFalse({"approved", "armed_at", "denied_at", "arm_offset"} & set(state))


if __name__ == "__main__":
    unittest.main()
