"""tools/ci_failures.py: the failed tests of a log as GitHub annotations."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import ci_failures  # noqa: E402

LINE, THIN = "=" * 70, "-" * 70


def log(count, text="AssertionError: 50% off"):
    parts = "".join("%s\nFAIL: test_%d (t.T)\n%s\nTraceback\n%s\n\n" % (LINE, n, THIN, text) for n in range(count))
    return "..F\n" + parts + THIN + "\nRan 9 tests in 1s\n\nFAILED (failures=%d)\n" % count


class Failures(unittest.TestCase):
    def test_names_and_errors_on_one_line_each(self):
        out = ci_failures.annotations(log(2).replace("\n", "\r\n"))
        self.assertEqual(len(out), 1)
        for text in ("test_0", "test_1", "50%25 off%0A"):
            self.assertIn(text, out[0] + "%0A")
        self.assertNotIn("\n", out[0])
        self.assertNotIn("FAILED (", out[0])

    def test_many_failures_keep_to_ten_and_a_crash_shows_the_end(self):
        self.assertEqual(len(ci_failures.annotations(log(200, "x" * 5000))), 10)
        self.assertIn("No module named x", ci_failures.annotations("a\n" * 5000 + "No module named x")[0])


if __name__ == "__main__":
    unittest.main()
