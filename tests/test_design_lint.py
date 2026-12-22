"""design_lint.py and the design/Default skill files. Temporary folders only."""
import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

SKILLS = Path(__file__).resolve().parent.parent / "templates" / "basic" / ".claude" / "skills"
sys.dont_write_bytecode = True
sys.path.insert(0, str(SKILLS / "design"))
import design_lint  # noqa: E402

GOOD_SVG = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 16 16"><title>pen</title><path d="M0 0"/></svg>'
GOOD_CSS = """@import url("a.css");
:root { --x: #111; --empty:; }
@media (prefers-reduced-motion: no-preference) { .a { animation: spin 1s; } }
.b::after { content: "};{"; background: url(data:image/png;base64,AA==); color: #000; background-color: white }
@keyframes spin { from { opacity: 0 } to { opacity: 1 } }
"""
GOOD_TOKENS = '{"color": {"blue": {"$value": "#00f"}, "link": {"$value": "{color.blue}"}}}'


def messages(check, text):
    return " | ".join(message for _, message in check(text))


class DesignLintTest(unittest.TestCase):
    def test_clean_inputs(self):
        self.assertEqual(design_lint.check_svg(GOOD_SVG), [])
        self.assertEqual(design_lint.check_css(GOOD_CSS), [])
        self.assertEqual(design_lint.check_json(GOOD_TOKENS), [])
        self.assertEqual(design_lint.check_html('<html lang="ko"><img src="a.png" alt=""></html>'), [])

    def test_svg(self):
        self.assertIn("svg syntax", messages(design_lint.check_svg, "<svg><path></svg>"))
        bare = messages(design_lint.check_svg, '<svg xmlns="http://www.w3.org/2000/svg"/>')
        self.assertIn("missing viewBox", bare)
        self.assertIn("a11y", bare)
        for box in ("0 0 16", "0 0 0 16", "a b c d", "0 0 nan 16"):
            self.assertIn("bad viewBox", messages(design_lint.check_svg, GOOD_SVG.replace("0 0 16 16", box)), box)

    def test_css(self):
        for text, want in ((".a { color: red;", "unclosed {"), (".a { } }", "unmatched }"),
                           (".a { color red; }", "bad declaration"), (".a { color: ; }", "bad declaration"),
                           ("color: red;", "bad declaration"), ("/* x", "unclosed comment"),
                           ('.a { content: "x }', "unclosed string"), (".a", "unfinished"),
                           (".a { color: #777; background: #888 }", "contrast"),
                           (".a { outline: none }", "focus-visible"),
                           (".a { animation: x 1s }", "reduced-motion")):
            self.assertIn(want, messages(design_lint.check_css, text), text)

    def test_tokens_and_html(self):
        for text, want in (("{", "json:"), ('{"a": 1, "a": 2}', "duplicate key"), ('{"a": NaN}', "not valid JSON"),
                           ("[]", "top level"), ('{"a": {"$value": "{no.such}"}}', "unresolved alias")):
            self.assertIn(want, messages(design_lint.check_json, text), text)
        page = messages(design_lint.check_html, "<html><img src=a.png></html>")
        self.assertIn("lang", page)
        self.assertIn("alt", page)

    def run_cli(self, *args):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
            code = design_lint.main(list(args))
        return code, out.getvalue()

    def test_cli(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "a.svg").write_text(GOOD_SVG, encoding="utf-8")
            (root / "package.json").write_text("{broken", encoding="utf-8")
            self.assertEqual(self.run_cli(tmp)[0], 0)
            (root / "tokens.json").write_text("{broken", encoding="utf-8")
            code, out = self.run_cli(tmp, "--json")
            self.assertEqual((code, len(json.loads(out)["findings"])), (1, 1))
            self.assertEqual(self.run_cli(str(root / "missing.svg"))[0], 2)


class SkillFilesTest(unittest.TestCase):
    def read(self, name):
        return (SKILLS / name / "SKILL.md").read_text(encoding="utf-8")

    def test_default_korean_name_matches_mode_default(self):
        korean, english = self.read("기본"), self.read("mode-default")
        self.assertIn("name: 기본\n", korean)
        same = english.replace("name: mode-default", "name: 기본").replace(
            "in this skill's folder", "in the `../mode-default` folder of this skill")
        self.assertEqual(korean.split(), same.split())
        self.assertIn("steps 7 and 8", korean)

    def test_no_undo_wording(self):
        for name in ("기본", "mode-default", "mode-reset"):
            for word in ("(undoable)", "undoably", "with undo"):
                self.assertNotIn(word, self.read(name), name)

    def test_design_skills(self):
        self.assertIn("MODE = `design`", self.read("design"))
        self.assertIn("MODE = `design` and `--lang ko`", self.read("디자인"))
        self.assertIn("../mode-default", self.read("design"))


if __name__ == "__main__":
    unittest.main()
