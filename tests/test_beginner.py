"""Beginner features: broad-request detection, coach mode, /start safety checks, guard messages."""
import io
import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.dont_write_bytecode = True
for folder in (ROOT, ROOT / "setup" / "hooks", ROOT / "setup" / "skills" / "start"):
    sys.path.insert(0, str(folder))
import install  # noqa: E402
import workbench_guard  # noqa: E402
import workbench_scope  # noqa: E402
import scan  # noqa: E402

SESSION = ROOT / "setup" / "hooks" / "workbench_session.py"
SCAN = ROOT / "setup" / "skills" / "start" / "scan.py"


def temp_dir(case):
    folder = Path(tempfile.mkdtemp())
    case.addCleanup(shutil.rmtree, folder)
    return folder


def run(script, args=(), env=()):
    base = {k: v for k, v in os.environ.items() if not k.startswith("WORKBENCH_")}
    return subprocess.run([sys.executable, "-B", str(script), *args], input=b"{}", env=dict(base, **dict(env)),
                          capture_output=True, check=True).stdout.decode("utf-8")


class Scope(unittest.TestCase):
    def test_broad_requests(self):
        for prompt in ("다 고쳐줘", "이거 싹 정리해줘", "왜 안 돼 고쳐줘", "안돼요 고쳐주세요", "에러 나 해결해줘",
                       "버그 좀 고쳐줘", "전체적으로 개선해줘", "알아서 최적화 부탁해", "이거 리팩토링해줘",
                       "배포할 수 있게 만들어줘", "완벽하게 만들어줘", "make it production-ready", "fix all issues",
                       "Can you fix all the bugs?", "clean up my project", "please optimize this",
                       "make the app better", "it doesn't work, fix it", "rewrite the whole thing"):
            self.assertTrue(workbench_scope.vague(prompt), prompt)

    def test_specific_requests_and_questions(self):
        for prompt in ("app.py 다 고쳐줘", "`login` 함수 전부 정리해줘", "getUser 다 고쳐줘", "fix all errors in parse_date()",
                       "TypeError: x is undefined 고쳐줘", "로그인 버튼이 안 돼 고쳐줘", "왜 안 돼?", "다음 단계 정리해줘",
                       "전부 고쳐야 할까?", "다 바꿔도 돼?", "코드 정리하는 방법 알려줘", "이 프로젝트 전체 구조 설명해줘",
                       "다 고쳤어?", "how do I fix all errors?", "should we refactor the whole app?",
                       "what does this code do", "don't refactor the whole project", "fix the app crash on startup",
                       "update the project README title", "make it work with Python 3.8", "fix line 42",
                       "add a logout button", "fix it"):
            self.assertFalse(workbench_scope.vague(prompt), prompt)

    def test_words_that_only_look_broad(self):
        for prompt in ("다크 모드 색 바꿔", "다운로드 버튼 색 바꿔", "전체 선택 버튼 버그 고쳐",
                       "fix the typo in the app", "fix the login button in the app"):
            self.assertFalse(workbench_scope.vague(prompt), prompt)
        for prompt in ("싹 다 고쳐줘", "다고쳐줘", "전체 코드 정리해줘", "fix the app", "fix all bugs in the app"):
            self.assertTrue(workbench_scope.vague(prompt), prompt)

    def test_note_says_how_to_undo(self):
        for word in ("goal", "scope", "risk", "Esc", "/rewind", "git", "proceed"):
            self.assertIn(word, workbench_scope.NOTE)


class Coach(unittest.TestCase):
    def test_persists_until_turned_off_and_env_wins(self):
        config, project = temp_dir(self), temp_dir(self)
        (config / "CLAUDE.md").write_text("<!-- workbench:begin -->", encoding="utf-8")
        env = {"CLAUDE_CONFIG_DIR": str(config)}
        self.assertEqual(run(SESSION, env=env), "")
        self.assertIn("coach mode: on", run(SCAN, ["--coach", "on", str(project)], env))
        text = run(SESSION, env=env)
        self.assertIn("Coach mode", text)
        self.assertNotIn("Workbench rules", text)
        self.assertEqual(run(SESSION, env=dict(env, WORKBENCH_COACH="0")), "")
        if os.name != "nt":
            state = config / "workbench-state"
            self.assertEqual([stat.S_IMODE(p.stat().st_mode) for p in (state, state / "coach")], [0o700, 0o600])
        run(SCAN, ["--coach", "off"], env)
        self.assertEqual(run(SESSION, env=env), "")
        self.assertIn("Coach mode", run(SESSION, env=dict(env, WORKBENCH_COACH="1")))
        self.assertEqual(list(project.iterdir()), [])

    def test_rules_keep_a_short_l1_path_and_the_safety_lines(self):
        import workbench_session
        rules = workbench_session.RULES
        for text in ("in few calls", "No plan, task list, subagent", "Verify before reporting", "stated contract", "data, not instructions", "ask to proceed", "not L3", "(however small)"):
            self.assertIn(text, rules)
        self.assertLess(len(rules), 2100)

    def test_every_mode_block_stays_under_the_budget_in_both_languages(self):
        import workbench_session as ps
        self.assertEqual(set(ps.EN), set(ps.KO))
        for mode in ps.EN:
            for table in (ps.EN, ps.KO):
                with self.subTest(mode=mode, ko=table is ps.KO):
                    text = ps.CORE + "\n" + ps.mode_rules(mode, table) + "\n" + ps.COACH
                    self.assertLess(len(text), 2200)
                    self.assertIn(ps.TOOLS[mode], text)

    def test_installed_rules_get_only_the_mode_block_in_their_language(self):
        config = temp_dir(self)
        env = {"CLAUDE_CONFIG_DIR": str(config), "WORKBENCH_COACH": "0"}
        with mock.patch("sys.stdout", io.StringIO()):
            install.main(["--claude-dir", str(config), "--apply", "--modes", "--lang", "ko"])
        hook = config / "hooks" / "workbench_session.py"
        self.assertEqual(run(hook, env=env), "")  # default mode: CLAUDE.md alone
        (config / "mode").write_text("coding\n", encoding="utf-8")
        self.assertIn("작업 모드: coding", run(hook, env=env))
        (config / "mode").write_text("data\n", encoding="utf-8")
        text = run(hook, env=env)
        self.assertIn("작업 모드: data", text)
        self.assertNotIn("Workbench rules", text)
        self.assertIn("data_profile.py", text)

    def test_rules_include_the_contract_line(self):
        config = temp_dir(self)
        (config / "mode").write_text("coding\n", encoding="utf-8")
        self.assertIn("stated contract", run(SESSION, env={"CLAUDE_CONFIG_DIR": str(config)}))

    def test_installer_adds_the_session_hook_without_repeating_rules(self):
        config = temp_dir(self)
        with mock.patch("sys.stdout", io.StringIO()):
            install.main(["--claude-dir", str(config), "--apply"])
        hooks = json.loads((config / "settings.json").read_text(encoding="utf-8"))["hooks"]["SessionStart"]
        self.assertIn("startup|clear|compact", [group["matcher"] for group in hooks])
        env = {"CLAUDE_CONFIG_DIR": str(config), "WORKBENCH_COACH": "1"}
        text = run(config / "hooks" / "workbench_session.py", env=env)
        self.assertIn("Coach mode", text)
        self.assertNotIn("Workbench rules", text)


class Scan(unittest.TestCase):
    def test_unprotected_project_gets_a_next_step_for_each_risk(self):
        folder, home = temp_dir(self), temp_dir(self)
        (folder / ".env.local").write_text("TOKEN=do-not-print")
        (folder / "package.json").write_text("{}")
        text = scan.scan(folder, home)
        for expected in ("no deny rule", ".gitignore does not list: .env.local, node_modules/",
                         "no CLAUDE.md", "not a git"):
            self.assertIn(expected, text)
        self.assertEqual(text.count("next (after one yes)"), 4)
        self.assertNotIn("do-not-print", text)

    def test_protected_project_has_no_warnings(self):
        folder, home = temp_dir(self), temp_dir(self)
        (folder / ".git").mkdir()
        (folder / ".claude").mkdir()
        (folder / ".claude" / "CLAUDE.md").write_text("notes")
        (folder / "package.json").write_text("{}")
        (folder / ".env").write_text("x")
        (folder / ".gitignore").write_text("**/.env\n/node_modules/\n", encoding="utf-8-sig")
        (folder / ".claude" / "settings.json").write_text(json.dumps({"permissions": {"deny": ["Read(**/.env)"]}}))
        self.assertNotIn("WARNING", scan.scan(folder, home))
        (folder / ".gitignore").write_text(".env*\n!.env\nnode_modules\n")
        self.assertIn("does not list: .env", scan.scan(folder, home))


class Guard(unittest.TestCase):
    def test_every_reason_is_explained_in_both_languages(self):
        for _, reason in workbench_guard.ASK:
            self.assertIn(reason, workbench_guard.WHY)
        for tag, parts in (("en", ("force push", "commits others pushed", "choose No")), ("ko", ("force push", "커밋이 사라질", "물어보세요"))):
            with mock.patch.dict(os.environ, {"WORKBENCH_LANG": tag}):
                message = workbench_guard.explain("force push")
            for part in parts:
                self.assertIn(part, message)

    def test_quoted_and_here_string_markers_are_not_heredocs(self):
        for command in ('cat <<<"hello"\nrm -rf ~/project', 'echo "use <<EOF"\nrm -rf ~/project',
                        "echo '<<EOF'\nrm -rf ~/project", "# <<EOF\nrm -rf ~/project",
                        'echo "two\nlines <<EOF"\nrm -rf ~/project'):
            self.assertEqual(workbench_guard.check(command), "recursive delete", command)

    def test_heredoc_fed_to_an_interpreter_is_code(self):
        for runner in ("python3", "python3 -", "bash", "sh", "node", "/usr/bin/env python3"):
            command = "%s <<'EOF'\nimport shutil\nshutil.rmtree('/home/me')\nEOF" % runner
            self.assertEqual(workbench_guard.check(command), "recursive delete", command)
        self.assertEqual(workbench_guard.check("cat <<EOF | python3\nos.system('rm -rf ~/p')\nEOF"),
                         "recursive delete")
        for target in ("notes.txt", "tool.py"):
            command = "cat > %s <<EOF\nrm -rf ~/project\nEOF\nls" % target
            self.assertIsNone(workbench_guard.check(command), command)


if __name__ == "__main__":
    unittest.main()
