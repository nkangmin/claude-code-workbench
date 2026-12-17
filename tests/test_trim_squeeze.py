"""Printed output of the trim hook: no ANSI codes, repeated runs counted, the log keeps everything."""
import io
import os
import sys
import tempfile
import unittest
from pathlib import Path

HOOKS = Path(__file__).resolve().parent.parent / "setup" / "hooks"
sys.dont_write_bytecode = True
sys.path.insert(0, str(HOOKS))
import workbench_trim_tests as trim  # noqa: E402


def run(text, status=1, keep=None):
    folder = tempfile.mkdtemp()
    path = os.path.join(folder, "log")
    with open(path, "wb") as f:
        f.write(text)
    out = io.BytesIO()
    with open(path, "rb") as source:
        whole = trim.filter_output(source, out, status, path)
    return out.getvalue().decode(), whole, path


class Squeeze(unittest.TestCase):
    def test_ansi_removed_from_shown_lines(self):
        shown, _ = trim.squeeze([b"\x1b[31mFAIL\x1b[0m test_a\n", b"\x1b]0;title\x07ok\n", b"\x1b[2K\x1b[1Gdone\n"])
        self.assertEqual(shown, [b"FAIL test_a\n", b"ok\n", b"done\n"])

    def test_repeated_line_and_frame_blocks_collapse(self):
        lines = [b"warn: x\n"] * 5 + [b'  File "a.py", line 3, in f\n', b"    f()\n"] * 4 + [b"end\n"]
        shown, cut = trim.squeeze(lines)
        self.assertTrue(cut)
        self.assertEqual(shown, [b"warn: x\n", b"... (repeated 4 more times)\n", b'  File "a.py", line 3, in f\n',
                                 b"    f()\n", b"... (repeated 3 more times)\n", b"end\n"])

    def test_two_repeats_and_distinct_lines_are_kept(self):
        lines = [b"a\n", b"a\n", b"b\n", b"c\n", b"b\n", b"c\n"]
        self.assertEqual(trim.squeeze(lines), (lines, False))

    def test_short_output_collapsed_keeps_the_log(self):
        text, whole, path = run(b"\x1b[31mwarn\x1b[0m\n" * 6 + b"FAILED x\n")
        self.assertFalse(whole)
        self.assertTrue(os.path.exists(path))
        self.assertIn("... (repeated 5 more times)", text)
        self.assertNotIn("\x1b", text)
        self.assertIn("full output: ", text)
        self.assertEqual(open(path, "rb").read().count(b"\x1b[31m"), 6)  # nothing hidden

    def test_short_plain_output_unchanged_and_whole(self):
        text, whole, _ = run(b"a\nb\nc\n")
        self.assertEqual((text, whole), ("a\nb\nc\n", True))  # the caller deletes its own log

    def test_long_output_tail_is_squeezed_and_width_counts_visible_text(self):
        body = b"".join(b"line %d\n" % i for i in range(150)) + b"\x1b[33mwarning: same\x1b[0m\n" * 30
        text, whole, path = run(body, status=0)
        self.assertNotIn("\x1b", text)
        self.assertIn("... (repeated 14 more times)", text)
        self.assertIn("full output: ", text)
        self.assertLess(len(text.splitlines()), 20)


class Commands(unittest.TestCase):
    def test_new_runners_match(self):
        for command in ("go vet ./...", "flake8 src", "pylint pkg", "pyright", "python -m flake8"):
            self.assertTrue(trim.PATTERN.fullmatch(command), command)

    def test_git_status_is_capped_not_machine_forms(self):
        self.assertEqual(trim.log_kind("git status"), "head")
        self.assertIsNone(trim.log_kind("git status --porcelain"))

    def test_git_status_long_output_keeps_first_80_and_log(self):
        text = "".join(" M file%d.py\n" % i for i in range(300)).encode()
        out = io.BytesIO()
        trim.cut_log(io.BytesIO(text), out, True, "/tmp/x.log")
        shown = out.getvalue().decode().splitlines()
        self.assertEqual(len(shown), 81)
        self.assertIn("300 lines", shown[-1])


if __name__ == "__main__":
    unittest.main()
