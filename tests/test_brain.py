"""The second brain: a folder the user chose, apart per mode, small in the conversation, and nothing in it is lost."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HOOKS = Path(__file__).resolve().parent.parent / "setup" / "hooks"


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name).resolve()
        self.home, self.config, self.state, self.proj = base / "home", base / "config", base / "state", base / "shop"
        for folder in (self.home / "Documents", self.config, self.state, self.proj):
            folder.mkdir(parents=True)
        self.env = dict(os.environ, HOME=str(self.home), USERPROFILE=str(self.home), CLAUDE_CONFIG_DIR=str(self.config),
                        WORKBENCH_STATE_DIR=str(self.state), CLAUDE_PROJECT_DIR=str(self.proj), PYTHONDONTWRITEBYTECODE="1")
        self.env.pop("WORKBENCH_DISABLED_HOOKS", None)
        self.mode("data")
        self.root = self.home / "Documents" / "워크벤치 두뇌"

    def mode(self, name):
        (self.config / "mode").write_text(name + "\n")

    def run_py(self, *args, code=0, **kw):
        out = subprocess.run([sys.executable, str(HOOKS / "workbench_brain.py"), *args], capture_output=True, env=self.env, cwd=self.proj, timeout=30, **kw)
        self.assertEqual(out.returncode, code, (out.stdout + out.stderr).decode("utf-8", "replace"))
        return (out.stdout + out.stderr).decode("utf-8")

    def make(self):
        self.run_py("init", str(self.home / "Documents"), "--lang", "ko")

    def hook(self, group="user-prompt", sid="s1", **data):
        out = subprocess.run([sys.executable, str(HOOKS / "workbench_dispatch.py"), group], capture_output=True, env=self.env, timeout=30,
                             input=json.dumps(dict({"session_id": sid, "cwd": str(self.proj)}, **data)).encode()).stdout.decode("utf-8")
        return out


class Languages(Base):
    def test_every_button_language_gets_its_own_folder_names(self):
        import workbench_brain as brain
        import workbench_lang
        for tag in workbench_lang.LABELS:
            for table in (brain.NAMES, brain.ASK, brain.HOME, brain.STYLE_HEAD, brain.LOG_WORDS):
                self.assertIn(tag, table)
            names = brain.NAMES[tag]
            self.assertEqual(set(names), set(brain.NAMES["en"]), tag)
            self.assertEqual(len({names[k] for k in ("common",) + brain.MODES}), len(brain.MODES) + 1, tag)
            self.assertIn("%s", brain.ASK[tag]["here"][0])
            self.assertIn("%s", brain.ASK[tag]["vault"][1])

    def test_a_japanese_brain_is_japanese_and_keeps_its_names(self):
        self.run_py("init", str(self.home / "Documents"), "--lang", "ja")
        root = self.home / "Documents" / "ワークベンチ頭脳"
        self.assertEqual(sorted(p.name for p in root.iterdir() if p.is_dir()), sorted("標準 コード 文書 調査 データ デザイン".split()))
        self.assertTrue((root / "ホーム.md").is_file())
        self.run_py("save", "--mode", "document", "--kind", "style", "--text", "短く", "--lang", "es")
        self.assertIn("短く", (root / "文書" / "スタイル.md").read_text("utf-8"))


class Folder(Base):
    def test_question_offers_places_that_exist_and_later(self):
        (self.home / "Library" / "CloudStorage" / "GoogleDrive-a@b.c" / "내 드라이브").mkdir(parents=True)
        vault = self.home / "vault"
        vault.mkdir()
        config = self.home / ".config" / "obsidian"
        config.mkdir(parents=True)
        (config / "obsidian.json").write_text(json.dumps({"vaults": {"1": {"path": str(vault)}, "2": {"path": "/gone"}}}))
        found = json.loads(self.run_py("ask", "--lang", "ko"))
        self.assertEqual([o["label"] for o in found["question"]["options"]], ["문서 폴더", "옵시디언 보관함", "Google Drive", "나중에"])
        self.assertEqual(found["paths"]["옵시디언 보관함"], str(vault / "워크벤치 두뇌"))

    def test_a_brain_made_before_is_offered_first_and_has_six_folders(self):
        drive = self.home / "Library" / "CloudStorage" / "GoogleDrive-a@b.c" / "내 드라이브" / "06.내 두뇌"
        drive.mkdir(parents=True)
        self.run_py("init", str(drive), "--lang", "ko")
        self.assertEqual(sorted(p.name for p in drive.iterdir() if p.is_dir()), sorted(["기본", "코딩", "문서", "리서치", "데이터", "디자인"]))
        (self.state / "brain.json").unlink()
        found = json.loads(self.run_py("ask", "--lang", "ko"))
        self.assertEqual(found["paths"][found["question"]["options"][0]["label"]], str(drive))

    def test_init_never_mixes_with_other_files_and_connects_again(self):
        full = self.home / "mine"
        full.mkdir()
        (full / "note.txt").write_text("x")
        self.run_py("init", str(full), "--lang", "ko")
        self.assertEqual(sorted(p.name for p in full.iterdir()), ["note.txt", "워크벤치 두뇌"])
        self.run_py("save", "--kind", "style", "--text", "표에는 단위를 쓴다")
        (self.state / "brain.json").unlink()
        self.assertIn("connected", self.run_py("init", str(full / "워크벤치 두뇌")))
        self.assertIn("표에는 단위를 쓴다", self.run_py("show", "data"))

    def test_bad_places_are_refused(self):
        system = os.path.join(os.environ.get("SystemRoot", "/usr"), "x")
        for path in ("relative/x", "/", "/etc/x", system, str(self.config / "x")):
            self.run_py("init", path, code=1)
        self.assertFalse((self.state / "brain.json").exists())

    def test_move_copies_and_leaves_the_old_folder(self):
        self.make()
        self.run_py("save", "--title", "매출 기준", "--text", "부가세 제외")
        self.run_py("move", str(self.home / "new"))
        self.assertIn(str(self.home / "new"), self.run_py("status"))
        self.assertIn("부가세 제외", self.run_py("show", "매출 기준"))
        self.assertTrue((self.root / "데이터" / "기억" / "매출 기준.md").is_file())


class Notes(Base):
    def setUp(self):
        super().setUp()
        self.make()

    def test_each_mode_sees_its_own_and_the_common_part(self):
        self.run_py("save", "--kind", "style", "--text", "표에는 단위를 쓴다")
        self.run_py("save", "--kind", "style", "--mode", "design", "--text", "버튼은 둥글게")
        self.run_py("save", "--kind", "style", "--mode", "common", "--text", "결론부터 말한다")
        data, design = self.run_py("context", "data"), self.run_py("context", "design")
        self.assertIn("표에는 단위를 쓴다", data)
        self.assertNotIn("버튼은 둥글게", data)
        self.assertIn("버튼은 둥글게", design)
        for text in (data, design):
            self.assertIn("결론부터 말한다", text)

    def test_the_same_style_is_stored_once_and_a_changed_note_keeps_its_old_text(self):
        for text in ("표에는 단위를 쓴다", "표에는 단위를 쓴다."):
            self.run_py("save", "--kind", "style", "--text", text)
        self.assertEqual(self.run_py("show", "data").count("단위"), 1)
        for text in ("1. 복사 2. 정리", "1. 복사 2. 대조"):
            self.run_py("save", "--kind", "flow", "--title", "월간 매출", "--text", text)
        self.assertIn("대조", self.run_py("show", "월간 매출"))
        old = list((self.root / "보관").rglob("*.md"))
        self.assertEqual(len(old), 1)
        self.assertIn("2. 정리", old[0].read_text(encoding="utf-8"))
        self.assertIn("[[데이터/흐름/월간 매출]]", (self.root / "데이터" / "목록.md").read_text(encoding="utf-8"))

    def test_secrets_and_escaping_titles(self):
        for text in ("비밀번호는 hunter2222", "key sk-ant-" + "a1" * 12, "900101-1234567"):
            self.run_py("save", "--title", "x", "--text", text, code=1)
        self.run_py("save", "--title", "../../밖으로", "--text", "x")
        self.assertEqual([p for p in self.home.rglob("*밖으로*") if self.root not in p.parents], [])

    def test_forget_needs_one_match_and_archives(self):
        self.run_py("save", "--kind", "style", "--text", "표에는 단위를 쓴다")
        self.run_py("save", "--kind", "style", "--text", "표에는 기준일을 쓴다")
        self.run_py("forget", "표에는", code=1)
        self.run_py("forget", "기준일을")
        self.assertNotIn("기준일", self.run_py("show", "data"))
        self.assertIn("단위", self.run_py("show", "data"))

    def test_a_large_brain_stays_small_in_the_conversation(self):
        folder = self.root / "데이터" / "기억"
        folder.mkdir()
        for n in range(300):
            (folder / ("메모 %03d.md" % n)).write_text("긴 내용 " * 200, encoding="utf-8")
        with open(self.root / "데이터" / "스타일.md", "a", encoding="utf-8") as f:
            f.write("".join("- 규칙 %d 번은 이렇게 한다\n" % n for n in range(200)))
        text = self.run_py("context", "data")
        self.assertLessEqual(len(text.encode("utf-8")), 1901)
        self.assertIn("more", text)
        self.assertIn("BRAIN save", text)


class Hooks(Base):
    def log(self, *items):
        path = self.proj.parent / "t.jsonl"
        with open(path, "a", encoding="utf-8") as f:
            f.write("".join(json.dumps(i, ensure_ascii=False) + "\n" for i in items))
        return str(path)

    def work(self, ident, asked, answer="됐다. 행 수가 맞습니다.", file="output/a.csv"):
        uses = [{"type": "tool_use", "name": "Write", "input": {"file_path": str(self.proj / file)}}] if file else []
        return self.log({"type": "user", "uuid": ident, "message": {"content": asked}},
                        {"type": "assistant", "message": {"content": uses + [{"type": "text", "text": answer}]}})

    def days(self):
        return [p.read_text(encoding="utf-8") for p in (self.root / "데이터" / "기록").glob("*.md")]

    def test_silent_without_a_folder_and_default_has_its_own(self):
        self.assertNotIn("Second brain", self.hook("session-start", hook_event_name="SessionStart", source="startup"))
        self.make()
        self.assertIn("Second brain (data)", self.hook("session-start", hook_event_name="SessionStart", source="startup"))
        self.mode("default")
        self.run_py("save", "--kind", "style", "--mode", "data", "--text", "표에는 단위를 쓴다")
        self.run_py("save", "--kind", "style", "--text", "결론부터 말한다")  # no --mode: the mode that is on
        seen = self.hook("session-start", hook_event_name="SessionStart", source="startup")
        self.assertIn("결론부터", seen)
        self.assertNotIn("단위", seen)
        self.hook("stop", hook_event_name="Stop", transcript_path=self.work("u1", "매출 정리해줘"))
        self.assertEqual(self.days(), [])
        self.assertEqual(len(list((self.root / "기본" / "기록").glob("*.md"))), 1)

    def test_a_fitting_note_comes_once_and_an_unrelated_request_gets_none(self):
        self.make()
        self.run_py("save", "--kind", "flow", "--title", "월간 매출 정리", "--tags", "엑셀", "--text", "먼저 환불 행을 뺀다")
        ask = lambda text, **kw: self.hook(hook_event_name="UserPromptSubmit", prompt=text, transcript_path="", **kw)
        self.assertNotIn("환불 행", ask("회의실 예약 현황 알려줘"))
        self.assertIn("환불 행", json.loads(ask("이번 달 월간 매출을 엑셀로 정리해줘"))["hookSpecificOutput"]["additionalContext"])
        self.assertNotIn("환불 행", ask("월간 매출 엑셀 다시 정리해줘"))
        self.assertIn("환불 행", json.loads(ask("월간 매출 엑셀 정리해줘", sid="s2"))["hookSpecificOutput"]["additionalContext"])

    def test_work_is_logged_once_without_secrets(self):
        self.make()
        path = self.work("u1", "매출 정리해줘 비밀번호: hunter2222")
        for _ in range(2):
            self.assertEqual(self.hook("stop", hook_event_name="Stop", transcript_path=path), "")
        self.hook("stop", hook_event_name="Stop", transcript_path=self.work("u2", "고마워", file=""))  # talk, no work
        self.work("u3", "차트 만들어줘", "차트를 만들었습니다.", "output/b.svg")
        self.hook("stop", hook_event_name="Stop", transcript_path=path)
        text, = self.days()
        self.assertEqual(text.count("## "), 2)
        for part in ("매출 정리해줘", "output/a.csv", "행 수가 맞습니다", "shop", "차트 만들어줘"):
            self.assertIn(part, text)
        self.assertNotIn("hunter2222", text)
        self.assertNotIn("고마워", text)
        self.assertIn("기록/", self.run_py("find", "차트", "--logs"))

    def test_a_missing_folder_stops_nothing(self):
        self.make()
        self.root.rename(self.home / "moved")
        self.assertEqual(self.hook("stop", hook_event_name="Stop", transcript_path=self.work("u1", "매출 정리해줘")), "")
        self.assertNotIn("Second brain (", self.hook("session-start", hook_event_name="SessionStart", source="startup"))
        self.assertFalse(self.root.exists())


class Words(unittest.TestCase):
    def test_plain_words(self):
        sys.path.insert(0, str(HOOKS))
        import workbench_router as router
        for prompt in ("두뇌 만들어줘", "제2의 두뇌 보여줘", "두뇌 위치 바꿔줘", "show my brain"):
            self.assertIn("workbench_brain.py", router.command_note(prompt), prompt)
        for prompt in ("앞으로는 표에 단위를 꼭 써줘", "이거 기억해줘", "항상 결론부터 말해 줘"):
            self.assertTrue(router.REMEMBER.search(prompt), prompt)
        for prompt in ("로그인 상태를 기억하는 기능 추가해줘", "매출 정리해줘"):
            self.assertFalse(router.REMEMBER.search(prompt), prompt)


if __name__ == "__main__":
    unittest.main()
