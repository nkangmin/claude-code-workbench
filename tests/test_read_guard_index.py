"""Read guard: inline index in a refusal, subsumed ranges, duplicate registration, research limit."""
import hashlib
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HOOKS = Path(__file__).resolve().parent.parent / "setup" / "hooks"
sys.dont_write_bytecode = True
sys.path.insert(0, str(HOOKS))
import workbench_index as index  # noqa: E402
import workbench_read_guard as guard  # noqa: E402


class Base(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.dir = Path(folder.name)
        patch = mock.patch.dict(os.environ, {"WORKBENCH_STATE_DIR": str(self.dir / "state"),
                                             "CLAUDE_CONFIG_DIR": str(self.dir / "config")})
        patch.start()
        self.addCleanup(patch.stop)

    def write(self, name, text):
        path = self.dir / name
        path.write_text(text, encoding="utf-8")
        return str(path)


class Index(Base):
    def test_python_symbols_have_line_ranges_and_no_literals(self):
        text = "\n".join("def f%d():\n    return 'SECRET-%d'\n" % (i, i) for i in range(40))
        out = index.build(self.write("a.py", text), len(text), ".py")
        self.assertIn("L1-2 f0", out)
        self.assertIn("more", out)
        self.assertNotIn("SECRET", out)
        self.assertLessEqual(len(out), index.CAP)
        self.assertLessEqual(len(out.split("; ")), index.MAX_LINES + 1)

    def test_other_languages_and_markdown(self):
        ts = "export function alpha() {\n}\nexport class Beta {\n}\n"
        self.assertIn("alpha", index.build(self.write("a.ts", ts), len(ts), ".ts"))
        self.assertIn("Beta", index.build(self.write("a.ts", ts), len(ts), ".ts"))
        md = "# Title\ntext\n## Part\n### Sub\n#### Deep\n"
        self.assertEqual(index.build(self.write("a.md", md), len(md), ".md"), "L1 # Title; L3 ## Part; L4 ### Sub")
        rst = "Title\n=====\n\nBody\n"
        self.assertEqual(index.build(self.write("a.rst", rst), len(rst), ".rst"), "L1 Title")

    def test_data_files_show_names_only_and_mask_secrets(self):
        csv = "id,api_token,name\n" + "1,SECRETVALUE,Ann\n" * 10
        out = index.build(self.write("a.csv", csv), len(csv), ".csv")
        self.assertIn("10 rows", out)
        self.assertIn("id, ***, name", out)
        self.assertNotIn("SECRETVALUE", out)
        self.assertIn("data_profile.py", out)
        js = json.dumps({"password": "hunter2", "items": [1, 2]})
        out = index.build(self.write("a.json", js), len(js), ".json")
        self.assertIn("***", out)
        self.assertNotIn("hunter2", out)
        jl = '{"id": 1, "email": "x@y.z"}\n' * 5
        out = index.build(self.write("a.jsonl", jl), len(jl), ".jsonl")
        self.assertNotIn("x@y.z", out)

    def test_unknown_or_broken_gives_empty(self):
        self.assertEqual(index.build(str(self.dir / "none.py"), 5, ".py"), "")
        self.assertEqual(index.build(self.write("a.bin", "x"), 1, ".bin"), "")

    def test_refusal_carries_the_index(self):
        text = "".join("def f%d():\n    pass\n" % i for i in range(3000))
        why = guard.reason({"file_path": self.write("big.py", text)})
        self.assertIn("Index: L1-2 f0", why)
        self.assertIn("offset and limit", why)


class Ranges(Base):
    def read(self, path, **kw):
        data = {"tool_name": "Read", "session_id": "s-9", "transcript_path": "t", "tool_input": dict(kw, file_path=path)}
        data.update(self.extra)
        return guard.repeat_read(data)

    extra = {}

    def test_subsumed_range_is_refused_once(self):
        path = self.write("a.txt", "x\n" * 500)
        self.assertFalse(self.read(path, offset=1, limit=100))
        self.assertEqual(self.read(path, offset=10, limit=20), "sub")
        self.assertFalse(self.read(path, offset=10, limit=20))  # repeating passes
        self.assertFalse(self.read(path, offset=90, limit=50))  # not inside: passes
        before = os.stat(path).st_mtime_ns
        self.write("a.txt", "y\n" * 500)
        os.utime(path, ns=(before + 10 ** 9,) * 2)  # a same-size rewrite can keep the mtime on Windows
        self.assertFalse(self.read(path, offset=10, limit=20))  # file changed

    def test_same_size_edit_with_restored_mtime_is_a_change(self):
        for name, text, edited in (("head.txt", "a" * 9000, "b" + "a" * 8999), ("tail.txt", "a" * 9000, "a" * 8999 + "b"),
                                   ("small.txt", "abc", "abd")):
            with self.subTest(name):
                path = self.write(name, text)
                before = os.stat(path).st_mtime_ns
                self.assertFalse(self.read(path))
                self.write(name, edited)
                os.utime(path, ns=(before, before))
                self.assertEqual((os.stat(path).st_mtime_ns, os.stat(path).st_size), (before, len(text)))
                self.assertFalse(self.read(path))
                self.assertTrue(self.read(path))  # unchanged again: refused once

    def test_unreadable_file_and_old_state_are_let_through(self):
        path = self.write("a.txt", "hello")
        self.assertFalse(self.read(path))
        with mock.patch.object(guard, "edge_hash", side_effect=OSError):
            self.assertFalse(self.read(path))
        state, = (self.dir / "state").glob("reads-*.json")
        info = os.stat(path)
        seen = json.loads(state.read_text(encoding="utf-8"))
        old = "%d:%d" % (info.st_mtime_ns, info.st_size)  # the stamp written before the hash was added
        state.write_text(json.dumps({k: old for k in seen}), encoding="utf-8")
        self.assertFalse(self.read(path))

    def test_no_limit_is_never_subsumed(self):
        path = self.write("a.txt", "x\n" * 500)
        self.assertFalse(self.read(path, offset=1, limit=100))
        self.assertFalse(self.read(path, offset=5))

    def test_second_registration_of_one_call_gets_the_same_answer(self):
        path = self.write("a.txt", "hello")
        self.extra = {"tool_use_id": "toolu_1"}
        first = [self.read(path), self.read(path)]
        self.assertEqual(first, [False, False])  # one call seen by two hooks
        self.extra = {"tool_use_id": "toolu_2"}
        self.assertEqual([self.read(path), self.read(path)], [True, True])  # the real repeat, denied for both
        self.extra = {"tool_use_id": "toolu_3"}
        self.assertEqual([self.read(path), self.read(path)], [False, False])


class Research(Base):
    def test_research_limit_is_12kb_and_names_web_reader(self):
        path = self.write("dump.txt", "".join("%d %s\n" % (i, hashlib.sha256(str(i).encode()).hexdigest()[:20] + " note") for i in range(550)))
        self.assertGreater(os.path.getsize(path), guard.RESEARCH_LIMIT)
        self.assertLess(os.path.getsize(path), guard.LIMIT)
        with mock.patch.object(guard, "active_mode", return_value="research"):
            self.assertIn("web-reader", guard.reason({"file_path": path}))
        with mock.patch.object(guard, "active_mode", return_value="coding"):
            self.assertIsNone(guard.reason({"file_path": path}))


if __name__ == "__main__":
    unittest.main()


class CleanPromptCost(unittest.TestCase):
    """Phase 2.4: a plain prompt costs 0 bytes of router/context directive."""

    def test_plain_prompts_add_nothing(self):
        sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "setup" / "hooks"))
        import workbench_context as ctx
        import workbench_router as router
        for prompt in ("hello there", "이 함수 이름 바꿔줘", "what does this do?"):
            self.assertEqual(router.route(prompt, "", ""), "")
        self.assertEqual(ctx.note(10000, 0), (None, 0))

    def test_directives_stay_short(self):
        sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "setup" / "hooks"))
        import workbench_router as router
        for _pattern, text in router.ROUTES:
            self.assertLessEqual(len(text.encode("utf-8")), 120)
