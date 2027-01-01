"""English by default, the user's language once it is known, and never Korean to someone who does not use it."""
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
HOOKS, SKILLS = ROOT / "setup" / "hooks", ROOT / "setup" / "skills"
sys.path.insert(0, str(HOOKS))
import workbench_lang as lang  # noqa: E402

HANGUL = re.compile("[가-힣]")


class Names(unittest.TestCase):
    def test_codes_and_names(self):
        for given, want in (("ko-KR", "ko"), ("ko_KR.UTF-8", "ko"), ("Korean", "ko"), ("日本語", "ja"), ("zh-Hant-TW", "zh-tw"), ("zh-Hans-CN", "zh"),
                            ("zh_HK.UTF-8", "zh-tw"), ("pt-BR", "pt"), ("es_419", "es"), ("C", ""), ("C.UTF-8", ""), ("POSIX", ""), ("", ""), ("english", "en"), ("; rm", "")):
            self.assertEqual(lang.normal(given), want, given)

    def test_script_of_a_message(self):
        for text, want in (("매출 정리해줘", "ko"), ("売上をまとめて", "ja"), ("请整理销售数据", "zh"), ("Сделай отчёт", "ru"), ("clean the sales data", ""),
                           ("limpia los datos", ""), ("fix `한글 함수` in app.py please", ""), ("12345", "")):
            self.assertEqual(lang.written_in(text), want, text)

    def test_the_mode_bar_has_the_same_button_words(self):
        mod = (HOOKS / "register.tsx").read_text(encoding="utf-8")
        for tag, words in lang.LABELS.items():
            self.assertEqual(len(words.split()), 6, tag)
            self.assertIn("modes: '%s'" % words, mod, tag)


    def test_changing_it_in_plain_words(self):
        import workbench_router as router
        for prompt in ("워크벤치 언어를 영어로 바꿔줘", "버튼 언어 바꿔줘", "set the workbench language to Spanish", "change the language of the buttons"):
            self.assertIn("workbench_lang.py", router.command_note(prompt), prompt)
        for prompt in ("fix the language menu button in app.tsx", "add a language picker to the site"):
            self.assertNotIn("workbench_lang.py", router.command_note(prompt), prompt)


class Stored(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.config = Path(tmp.name).resolve()
        self.env = {k: v for k, v in os.environ.items() if k not in ("LC_ALL", "LC_MESSAGES", "LANG", "WORKBENCH_LANG", "WORKBENCH_STATE_DIR")}
        self.env.update(CLAUDE_CONFIG_DIR=str(self.config), HOME=str(self.config), USERPROFILE=str(self.config), PYTHONDONTWRITEBYTECODE="1")
        patch = mock.patch.dict(os.environ, self.env, clear=True)
        patch.start()
        self.addCleanup(patch.stop)

    def run_py(self, script, *args, **env):
        out = subprocess.run([sys.executable, str(script), *args], stdin=subprocess.DEVNULL, capture_output=True, timeout=60, env=dict(self.env, **env), cwd=self.config)
        return out.stdout.decode("utf-8")

    def test_order_setting_system_english(self):
        with mock.patch.object(lang, "system", return_value=""):
            self.assertEqual(lang.current(), "en")
        (self.config / "workbench-state" / "lang.json").unlink()
        with mock.patch.object(lang, "system", return_value="fr"):
            self.assertEqual(lang.current(), "fr")
            (self.config / "workbench-state" / "lang.json").unlink()
            (self.config / "settings.json").write_text('{"language": "japanese"}')
            self.assertEqual(lang.current(), "ja")

    def test_only_the_first_message_settles_a_guess(self):
        with mock.patch.object(lang, "system", return_value="en"):
            lang.learn("/coding")
            lang.learn("売上データを整理して")
            self.assertEqual(lang.current(), "ja")
            lang.learn("매출 정리해줘")
            self.assertEqual(lang.current(), "ja")

    def test_a_choice_by_the_user_stays(self):
        lang.main(["set", "Spanish"])
        lang.learn("매출 정리해줘")
        self.assertEqual(lang.current(), "es")
        self.assertEqual(lang.main(["set", "??"]), 2)

    def test_the_settled_language_is_kept_for_every_message(self):
        with mock.patch.object(lang, "system", return_value="en"):
            lang.learn("please tidy the sales data")
            lang.learn("매출 정리해줘")
            self.assertEqual((lang.current(), lang.of("매출 정리해줘")), ("en", "en"))

    def test_questions_english_korean_and_to_translate(self):
        pick = SKILLS / "mode-pick" / "pick.py"
        english = self.run_py(pick, "stage1", "data", WORKBENCH_LANG="en")
        self.assertFalse(HANGUL.search(english))
        self.assertNotIn("translate_to", english)
        self.assertTrue(HANGUL.search(self.run_py(pick, "stage1", "data", WORKBENCH_LANG="ko")))
        other = json.loads(self.run_py(pick, "stage1", "data", WORKBENCH_LANG="de"))
        self.assertEqual(other["translate_to"], "de")

    def test_guard_speaks_one_language(self):
        data = json.dumps({"tool_name": "Bash", "tool_input": {"command": "git push --force"}}).encode()
        for tag, korean in (("en", False), ("ja", False), ("ko", True)):
            out = subprocess.run([sys.executable, str(HOOKS / "workbench_guard.py")], input=data, capture_output=True, timeout=30,
                                 env=dict(self.env, WORKBENCH_LANG=tag)).stdout.decode("utf-8")
            reason = json.loads(out)["hookSpecificOutput"]["permissionDecisionReason"]
            self.assertEqual(bool(HANGUL.search(reason)), korean, reason)

    def test_status_line(self):
        self.assertIn("Coding", self.run_py(HOOKS / "workbench_statusline.py", WORKBENCH_LANG="en"))
        self.assertIn("コード", self.run_py(HOOKS / "workbench_statusline.py", WORKBENCH_LANG="ja"))


if __name__ == "__main__":
    unittest.main()
