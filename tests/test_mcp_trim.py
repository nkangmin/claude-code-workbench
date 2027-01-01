import json, os, random, subprocess, sys, unittest
HOOK = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "setup", "hooks", "workbench_mcp_trim.py")
sys.path.insert(0, os.path.dirname(HOOK))
import workbench_mcp_trim as t


def run(payload, env=None):
    raw = payload if isinstance(payload, bytes) else json.dumps(payload).encode()
    p = subprocess.run([sys.executable, HOOK], input=raw, capture_output=True, env=dict(os.environ, **(env or {})))
    return p.returncode, p.stdout.decode(), p.stderr.decode()


def body(out):
    return out[len(t.NOTE):] if out.startswith(t.NOTE) else out


ROWS = [{"id": i, "이름": "고객 %d" % i, "금액": 1000.50 + i, "memo": None, "tags": ["a", "b"]} for i in range(200)]


class Trim(unittest.TestCase):
    def check(self, text):
        out = t.shorten(text)
        self.assertIsNotNone(out)
        self.assertEqual(json.loads(json.dumps(t.unpack(json.loads(body(out))))), json.loads(text))
        return out

    def test_nested_table_keeps_every_value(self):
        text = json.dumps({"results": ROWS, "next": None}, ensure_ascii=False, indent=2)
        self.assertLess(len(self.check(text)), len(text) * 0.6)

    def test_number_spelling_survives(self):
        text = "[" + ",\n   ".join('{"identifier":12345678901234567890123,"amount":1.0,"rate":1e5,"zero":-0}' for _ in range(90)) + "]"
        out = self.check(text)
        for s in ("12345678901234567890123", "1.0", "1e5", "-0"):
            self.assertEqual(out.count(s), 90)

    def test_odd_row_stays_in_place(self):
        rows = ROWS[:100] + [{"other": 1}] + ROWS[100:]
        self.check(json.dumps(rows, indent=1))

    def test_left_alone(self):
        big = "x" * 9000
        for text in (big, '{"a":1}', json.dumps({"a": big}), "[" + "1, " * 5000, '{"a":NaN,"b":"%s"}' % (" " * 5000),
                     json.dumps([{"$cols": [i], "$rows": [], "k": "v" * 20} for i in range(200)], indent=4),
                     '{"a":1,"a":2,%s"b":3}' % (" " * 9000), "[" * 100000):
            self.assertIsNone(t.shorten_or_none(text))

    def test_random_round_trip(self):
        rnd = random.Random(7)
        def make(d):
            k = rnd.randrange(7 if d else 4)
            if k == 0: return rnd.choice([None, True, False, "", "한글\n\"q\"", "\u2028"])
            if k == 1: return rnd.randrange(-10**20, 10**20)
            if k == 2: return rnd.random() * 10 ** rnd.randrange(-9, 9)
            if k == 3: return "s" * rnd.randrange(9)
            if k == 4: return {c: make(d - 1) for c in rnd.sample("abcdef", rnd.randrange(5))}
            if k == 5: return [make(d - 1) for _ in range(rnd.randrange(6))]
            keys = rnd.sample("abcdef", 3)
            return [{c: make(d - 1) for c in keys} for _ in range(rnd.randrange(3, 9))]
        for _ in range(3000):
            v = t.parse(json.dumps(make(4)))
            self.assertEqual(t.dump(t.unpack(t.parse(t.dump(t.pack(v)), dict))), t.dump(v))


class Hook(unittest.TestCase):
    TEXT = json.dumps({"rows": ROWS}, indent=2)

    def test_shapes(self):
        block = {"type": "text", "text": self.TEXT}
        image = {"type": "image", "data": "zz"}
        for response in ([block, image], {"content": [block, image]}):
            code, out, err = run({"tool_name": "mcp__db__query", "tool_response": response})
            new = json.loads(out)["hookSpecificOutput"]["updatedToolOutput"]
            self.assertEqual((code, err, new[1]), (0, "", image))
            self.assertEqual(t.unpack(json.loads(body(new[0]["text"]))), {"rows": ROWS})
        new = json.loads(run({"tool_name": "mcp__db__query", "tool_response": self.TEXT})[1])
        self.assertIsInstance(new["hookSpecificOutput"]["updatedToolOutput"], str)

    def test_silent(self):
        block = [{"type": "text", "text": self.TEXT}]
        for payload in (b"", b"not json", b"[]", {"tool_name": "Bash", "tool_response": self.TEXT}, {"tool_name": "mcp__a__b"},
                        {"tool_name": "mcp__a__b", "tool_response": {"content": block, "isError": True}}):
            self.assertEqual(run(payload), (0, "", ""))
        for off in ("x, mcptrim", "all"):
            self.assertEqual(run({"tool_name": "mcp__a__b", "tool_response": block}, {"WORKBENCH_DISABLED_HOOKS": off}), (0, "", ""))

    def test_second_pass_is_silent(self):
        self.assertIsNone(t.shorten_or_none(t.shorten(self.TEXT)))


if __name__ == "__main__":
    unittest.main()
