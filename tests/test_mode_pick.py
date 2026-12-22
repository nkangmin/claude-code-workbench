"""skills/mode-pick: taxonomy shape, AskUserQuestion limits, save and detect."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SKILLS = ROOT / "templates" / "basic" / ".claude" / "skills"
SCRIPT = SKILLS / "mode-pick" / "pick.py"
TAXONOMY = json.loads((SKILLS / "mode-pick" / "taxonomy.json").read_text(encoding="utf-8"))
MODES = {"coding": "코딩", "document": "문서", "data": "데이터", "research": "리서치"}  # with entry skills here
ALL_MODES = set(MODES) | {"design"}


class Base(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.temp = Path(temp.name)
        self.root = self.temp / ".claude"
        self.state = self.root / "workbench-state"

    def pick(self, *args, code=0):
        env = dict(os.environ, CLAUDE_CONFIG_DIR=str(self.root), PYTHONUTF8="1")
        run = subprocess.run([sys.executable, str(SCRIPT)] + list(args), capture_output=True, env=env, timeout=60)
        self.assertEqual(run.returncode, code, run.stdout + run.stderr)
        return json.loads(run.stdout.decode("utf-8"))


class TaxonomyTest(unittest.TestCase):
    def test_shape(self):
        self.assertEqual(set(TAXONOMY), ALL_MODES)
        for mode, categories in TAXONOMY.items():
            self.assertEqual(len(categories), 9 if mode == "document" else 8, mode)
            for lang in ("en", "ko"):
                names = [c[lang] for c in categories] + [s[lang] for c in categories for s in c["subs"]]
                self.assertEqual(len(names), len({n.casefold() for n in names}), (mode, lang))
                for name in names:
                    self.assertTrue(0 < len(name) <= 34 and "," not in name, name)
            for category in categories:
                self.assertTrue(5 <= len(category["subs"]) <= 8, category["id"])


class PayloadTest(Base):
    def check(self, call):
        questions = call["questions"]
        self.assertTrue(1 <= len(questions) <= 4)
        self.assertEqual(len(questions), len({q["question"] for q in questions}))
        for q in questions:
            self.assertEqual(set(q), {"question", "header", "multiSelect", "options"})
            self.assertTrue(0 < len(q["header"]) <= 12, q["header"])
            self.assertTrue(2 <= len(q["options"]) <= 4, q["question"])
            labels = [o["label"] for o in q["options"]]
            self.assertEqual(len(labels), len(set(labels)))
            self.assertTrue(all(o["description"] for o in q["options"]))

    def test_every_mode_and_category_is_within_limits(self):
        for mode, categories in TAXONOMY.items():
            for lang in ("en", "ko"):
                first = self.pick("stage1", mode, "--lang", lang)
                self.assertIsNone(first["recent"])
                self.assertEqual(len(first["calls"]), 1)
                self.check(first["calls"][0])
                offered = [o["label"] for q in first["calls"][0]["questions"] for o in q["options"]]
                self.assertEqual(offered, [c[lang] for c in categories])
                calls = self.pick("stage2", mode, *offered, "--lang", lang)["calls"]
                self.assertEqual([len(c["questions"]) for c in calls], [4, 4, 4, 4] + [2] * (mode == "document"))
                for call in calls:
                    self.check(call)
                    self.assertTrue(all(q["multiSelect"] for q in call["questions"]))
                subs = [o["label"] for c in calls for q in c["questions"] for o in q["options"]]
                self.assertEqual(subs, [s[lang] for c in categories for s in c["subs"]])
        self.assertFalse(self.root.exists(), "asking writes nothing")

    def test_notion_and_design_categories(self):
        notion = [c for c in TAXONOMY["document"] if c["id"] == "notion"][0]
        self.assertEqual(notion["ko"], "노션 (Notion)")
        first = self.pick("stage1", "document", "--lang", "ko")["calls"][0]["questions"]
        self.assertEqual([len(q["options"]) for q in first], [3, 3, 3])
        self.assertEqual([c["ko"] for c in TAXONOMY["design"]],
                         ["웹·UI/UX 디자인", "모션·인터랙션 디자인", "포스터·인쇄·편집", "브랜드·로고·아이덴티티",
                          "SNS·마케팅 비주얼", "디자인 시스템·토큰", "3D·일러스트·아이콘", "프로토타입·피그마 협업"])
        self.assertEqual({len(c["subs"]) for c in TAXONOMY["design"]}, {5})

    def test_three_categories_take_two_calls(self):
        calls = self.pick("stage2", "coding", "build", "debug", "test")["calls"]
        self.assertEqual([len(c["questions"]) for c in calls], [4, 2])

    def test_recent_question_only_after_a_save(self):
        self.pick("save", "coding", "Debugging", "Failing test")
        first = self.pick("stage1", "coding", "--lang", "ko")
        self.assertEqual(first["recent"], ["디버깅", "실패하는 테스트"])
        self.assertEqual(len(first["calls"]), 2)
        for call in first["calls"]:
            self.check(call)
        self.assertFalse(first["calls"][0]["questions"][0]["multiSelect"])
        self.assertIsNone(self.pick("stage1", "data")["recent"])


class SaveTest(Base):
    def task(self):
        return json.loads((self.state / "active-task.json").read_text(encoding="utf-8"))

    def test_save_writes_task_and_recent_but_not_mode(self):
        self.pick("save", "coding", "실패하는 테스트", "디버깅", "테스트", "--lang", "ko")
        task = self.task()
        self.assertEqual((task["mode"], task["path"]), ("coding", ["디버깅", "실패하는 테스트", "테스트"]))
        self.assertIsInstance(task["ts"], int)
        self.pick("save", "data", "Cleaning")
        self.pick("save", "coding", "--recent")
        self.assertEqual(self.task()["path"], ["Debugging", "Failing test", "Testing"])
        recent = json.loads((self.state / "recent-picks.json").read_text(encoding="utf-8"))
        self.assertEqual(set(recent), {"coding", "data"})
        self.assertFalse((self.root / "mode").exists())

    def test_bad_input_writes_nothing(self):
        for args in (("save", "coding"), ("save", "coding", "nonsense"), ("save", "coding", "--recent"),
                     ("save", "other", "Debugging"), ("stage2", "coding")):
            self.assertIn("error", self.pick(*args, code=2))
        self.assertFalse(self.root.exists())

    def test_broken_recent_file_is_ignored(self):
        self.state.mkdir(parents=True)
        (self.state / "recent-picks.json").write_text("{broken", encoding="utf-8")
        self.assertIsNone(self.pick("stage1", "coding")["recent"])
        self.pick("save", "coding", "Debugging")

    def test_status_line_shows_the_saved_path(self):
        sys.path.insert(0, str(ROOT / "setup" / "hooks"))
        self.addCleanup(sys.path.pop, 0)
        import workbench_statusline
        self.pick("save", "research", "Fact check", "Check numbers")
        self.assertEqual(workbench_statusline.breadcrumb(str(self.root), "research"), ["Fact check", "Check numbers"])


class DetectTest(Base):
    def test_languages_from_manifests(self):
        repo = self.temp / "repo"
        for name in ("pyproject.toml", "web/package.json", "web/tsconfig.json", "node_modules/go.mod"):
            path = repo / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("", encoding="utf-8")
        self.assertEqual(self.pick("detect", str(repo))["languages"], ["javascript", "python", "typescript"])
        self.assertIn("error", self.pick("detect", str(repo / "missing"), code=2))


class SkillFilesTest(unittest.TestCase):
    def test_entry_skills_go_through_the_picker(self):
        for name in list(MODES) + list(MODES.values()) + ["mode-pick"]:
            text = (SKILLS / name / "SKILL.md").read_text(encoding="utf-8")
            self.assertIn("disable-model-invocation: true", text, name)
            self.assertIn("PICK.md", text, name)


if __name__ == "__main__":
    unittest.main()
