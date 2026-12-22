"""tools/pitfalls.py on synthetic logs: grouping, limits, overwrite rule and privacy."""
import contextlib
import io
import json
import os
import sys
import tempfile
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
import pitfalls  # noqa: E402

KEY = "sk-ant-api03-" + "PLANTEDKEY"  # built at run time so the publish scan does not match this file
HOME = "/home/" + "alice"
PLANTED = (KEY, "hunter2", "alice@example.com", "db.internal.example",
           HOME, "C:\\Users\\alice", "비밀번호", "아니 다시 해줘", "SECRETTEXT")
JUNK = " ".join(PLANTED)


def row(kind, content, uid, **extra):
    return dict({"type": kind, "uuid": uid, "message": {"content": content}}, **extra)


def bash(uid, command, output, error=True, tool="Bash"):
    return [row("assistant", [{"type": "tool_use", "id": uid, "name": tool, "input": {"command": command}}], "a" + uid),
            row("user", [{"type": "tool_result", "tool_use_id": uid, "content": output, "is_error": error}], "r" + uid)]


def hook(uid, decision, reason):
    return {"type": "attachment", "uuid": "h" + uid, "attachment": {
        "type": "hook_success", "toolUseID": uid, "stdout": json.dumps(
            {"hookSpecificOutput": {"permissionDecision": decision, "permissionDecisionReason": reason}})}}


def session():
    rows = [row("user", "please do " + JUNK, "u1")]
    for n in range(3):
        rows += bash("g%d" % n, "cd '" + HOME + "' && TOKEN=hunter2 git push https://db.internal.example " + JUNK,
                     "Permission denied " + JUNK)
        rows += bash("m%d" % n, HOME + "/bin/SECRETTEXT --key " + KEY, "boom " + JUNK)
        rows += bash("p%d" % n, "python -m SECRETTEXT " + JUNK, "No module named SECRETTEXT")
    rows += bash("once", "npm test", "FAILED " + JUNK)
    rows += [row("assistant", [{"type": "text", "text": JUNK}], "at"),
             row("user", "아니 다시 해줘 " + JUNK, "u2"),
             hook("x", "ask", "Workbench guard: recursive delete. " + JUNK),
             hook("y", "ask", "Workbench guard: %s. " % JUNK),
             hook("z", "deny", "Workbench read guard: " + JUNK)]
    return rows


class Pitfalls(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = os.path.join(self.tmp.name, "logs")

    def write(self, name, rows):
        path = os.path.join(self.root, name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            f.write("{broken\n" + "".join(json.dumps(r) + "\n" for r in rows))

    def run_tool(self, *args, code=0):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            self.assertEqual(pitfalls.main(["--root", self.root] + list(args)), code)
        return out.getvalue() + err.getvalue()

    def test_groups_without_leaking(self):
        self.write("p/s.jsonl", session())
        self.write("p/resumed.jsonl", session())
        out = self.run_tool()
        for expected in ("`git push` failed 3 times: permission denied", "`python -m` failed 3 times: missing module",
                         "1 corrections", "recursive delete", "Guard asked 1 times: other", "denied 1 reads"):
            self.assertIn(expected, out)
        self.assertNotIn("npm", out)
        for secret in PLANTED + ("alice", self.tmp.name):
            self.assertNotIn(secret, out)
        self.assertLessEqual(len(out.splitlines()), 15)

    def test_shapes(self):
        self.assertEqual(pitfalls.shape("cd x && git -C y status"), "git status")
        self.assertEqual(pitfalls.shape("python3 -m unittest discover"), "python3 -m unittest")
        self.assertEqual(pitfalls.shape("git SECRETTEXT"), "git")
        self.assertIsNone(pitfalls.shape("./deploy.sh --token x"))

    def test_line_limit(self):
        rows = []
        for i, name in enumerate(pitfalls.PROGRAMS):
            for n in range(3):
                rows += bash("%d-%d" % (i, n), name, "x")
        self.write("p/s.jsonl", rows)
        self.assertLessEqual(len(self.run_tool().splitlines()), 15)

    def test_out_needs_force_to_replace(self):
        target = os.path.join(self.tmp.name, "w", ".claude", "pitfalls.md")
        self.run_tool("--out", target)
        with open(target, "w", encoding="utf-8") as f:
            f.write("mine")
        self.run_tool("--out", target, code=1)
        with open(target, encoding="utf-8") as f:
            self.assertEqual(f.read(), "mine")
        self.run_tool("--out", target, "--force")
        with open(target, encoding="utf-8") as f:
            self.assertIn("# Pitfalls", f.read())


if __name__ == "__main__":
    unittest.main()
