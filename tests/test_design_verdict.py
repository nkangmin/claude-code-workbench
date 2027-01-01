import contextlib, io, json, os, sys, tempfile, unittest
HERE = os.path.dirname(os.path.abspath(__file__))
sys.dont_write_bytecode = True
sys.path.insert(0, os.path.join(HERE, "..", "setup", "library", "design-audit"))
import verdict


def card(scores, **more):
    return dict({"designExists": True, "scores": {str(i + 1): s for i, s in enumerate(scores)},
                 "evidence": {str(i + 1): "a.css:1" for i in range(10)}}, **more)


class Verdict(unittest.TestCase):
    def run_main(self, text):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "card.json")
            with open(path, "w", encoding="utf-8") as f:
                f.write(text)
            out, err = io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                code = verdict.main([path])
        return code, out.getvalue(), err.getvalue()

    def test_rule(self):
        for scores, want, note in (([2] * 10, "REFINE", None), ([2] * 9 + [1], "REDESIGN", None),
                                   ([0] + [3] * 9, "REDESIGN", "zero-on-non-load-bearing"),
                                   ([3, 0] + [3] * 8, "REDESIGN", None), ([0] * 10, "REDESIGN", None)):
            got = verdict.judge(card(scores))
            self.assertEqual((got["verdict"], got["note"], got["total"]), (want, note, sum(scores)))

    def test_new_and_repeat(self):
        text = '{"designExists": false}'
        first = self.run_main(text)
        self.assertEqual(json.loads(first[1])["verdict"], "NEW")
        self.assertEqual(first, self.run_main(text))

    def test_bad_cards(self):
        missing = card([2] * 10)
        del missing["scores"]["4"]
        empty = card([2] * 10)
        empty["evidence"]["7"] = " "
        for bad, word in ((missing, "principle 4"), (empty, "principle 7"), (card([2] * 9 + [4]), "principle 10"),
                          (card([True] + [2] * 9), "principle 1"), (card([2.5] + [2] * 9), "principle 1"), ([], "object"), ({}, "designExists")):
            code, out, err = self.run_main(json.dumps(bad))
            self.assertEqual((code, out), (1, ""))
            self.assertIn(word, err)
        self.assertEqual(self.run_main("not json")[0], 1)


if __name__ == "__main__":
    unittest.main()
