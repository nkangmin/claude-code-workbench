"""Capping of unbounded git log/diff and docker/kubectl logs by setup/hooks/workbench_trim_tests.py."""
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HOOKS = Path(__file__).resolve().parent.parent / "setup" / "hooks"
sys.dont_write_bytecode = True
sys.path.insert(0, str(HOOKS))
import workbench_trim_tests as trim  # noqa: E402


class Which(unittest.TestCase):
    def test_capped(self):
        for command in ("git log", "git log --oneline main", "git --no-pager log -p", "git diff", "git diff HEAD~1 -- a",
                        "git diff --cached", "git status", "git status -s", "git -C src status", "docker logs web", "docker logs -t web", "kubectl logs pod-1",
                        "kubectl logs -n prod pod-1", "kubectl logs -n5 pod-1"):
            kind = "head" if command.startswith("git") else "tail"
            self.assertEqual(trim.log_kind(command), kind, command)

    def test_left_alone(self):
        for command in ("git log -n 5", "git log -n5", "git log -5", "git log --max-count=5", "git log --max-count 5",
                        "git log --follow a.py", "git log --output=x", "git diff --output x", "git diff --stat",
                        "git diff --stat=80", "git diff --name-only", "git diff --name-status", "git log | head",
                        "git log > a", "git diff && ls", "git log $(x)", "git log\nls", "git logx", "git status --porcelain",
                        "git status -z", "git status --porcelain=v2",
                        "docker logs -f web", "docker logs --follow web", "docker logs -tf web",
                        "docker logs --tail 5 web", "docker logs --tail=5 web", "docker logs -n 5 web",
                        "docker ps","kubectl logs -f p", "kubectl logs --follow=true p",
                        "kubectl logs --tail=5 p", "kubectl get pods", "kubectl logs p 2>&1"):
            self.assertIsNone(trim.log_kind(command), command)


class Cut(unittest.TestCase):
    def cut(self, data, head):
        out = io.BytesIO()
        whole = trim.cut_log(io.BytesIO(data), out, head, "C:\\t\\x.log")
        return whole, out.getvalue()

    def test_short_output_is_byte_for_byte(self):
        for data in (b"", b"a", b"a\r\nb", b"x" * 900 + b"\n", b"l\n" * trim.KEEP_ALL):
            self.assertEqual(self.cut(data, True), (True, data))

    def test_long_output_keeps_the_right_end(self):
        data = b"".join(b"%d\n" % i for i in range(trim.KEEP_ALL + 1))
        for head, first, last in ((True, 0, trim.TAIL - 1), (False, trim.KEEP_ALL + 1 - trim.TAIL, trim.KEEP_ALL)):
            whole, out = self.cut(data, head)
            lines = out.decode().splitlines()
            self.assertFalse(whole)
            self.assertEqual((lines[0], lines[-2], len(lines)), (str(first), str(last), trim.TAIL + 1))
            self.assertIn("of %d lines shown, full output: C:/t/x.log]" % (trim.KEEP_ALL + 1), lines[-1])


class Hook(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.dir, True)

    def run_hook(self, command, mode="default", entry="cli", **rules):
        (self.dir / "settings.json").write_text(json.dumps({"permissions": rules}), encoding="utf-8")
        env = dict(os.environ, CLAUDE_CODE_ENTRYPOINT=entry, CLAUDE_CONFIG_DIR=str(self.dir),
                   CLAUDE_PROJECT_DIR=str(self.dir), WORKBENCH_DISABLED_HOOKS="")
        data = {"permission_mode": mode, "cwd": str(self.dir), "tool_input": {"command": command}}
        out = subprocess.run([sys.executable, str(HOOKS / "workbench_trim_tests.py")], env=env,
                             input=json.dumps(data).encode(), capture_output=True, check=True).stdout
        return json.loads(out)["hookSpecificOutput"] if out else None

    def test_no_new_prompt(self):
        for mode in ("default", "acceptEdits", "dontAsk", "plan"):
            self.assertIsNone(self.run_hook("git log", mode=mode), mode)
        for block in ("deny", "ask"):
            self.assertIsNone(self.run_hook("git log", **{"allow": ["Bash"], block: ["Bash(git *)"]}))
        self.assertIsNone(self.run_hook("git log HEAD~3", allow=["Bash"]))  # shell syntax: never auto-allowed

    def test_wrapped_when_allowed_or_nobody_is_asked(self):
        if not trim.managed(str(self.dir)):
            out = self.run_hook("git log", allow=["Bash(git log:*)"])
            self.assertEqual(out["permissionDecision"], "allow")
            self.assertRegex(out["updatedInput"]["command"],
                             r"^set -o pipefail; git log 2>&1 \| .* --collect head\w+; .* --filter$")
        out = self.run_hook("kubectl logs p", mode="bypassPermissions", entry="sdk-cli")
        self.assertNotIn("permissionDecision", out)
        self.assertIn("--collect tail", out["updatedInput"]["command"])

    def test_mode_and_allow_rule_matrix(self):
        if trim.managed(str(self.dir)):
            self.skipTest("an organization policy is present: the hook never answers allow")
        for command, rule, is_log in (("git log", "Bash(git log:*)", True), ("npm test", "Bash(npm test:*)", False)):
            for mode in ("default", "acceptEdits", "auto", "bypassPermissions", "plan", "dontAsk"):
                for allowed in (False, True):
                    for entry in ("cli", "sdk-cli"):
                        with self.subTest(command=command, mode=mode, allowed=allowed, entry=entry):
                            out = self.run_hook(command, mode=mode, entry=entry, allow=[rule] if allowed else [])
                            no_prompt = mode in ("auto", "bypassPermissions")
                            says_allow = allowed and mode in ("default", "acceptEdits", "dontAsk")
                            person = entry == "cli" and mode != "dontAsk" and not is_log
                            self.assertEqual(out is not None, no_prompt or says_allow or person)
                            if out is not None:
                                self.assertEqual(out.get("permissionDecision"), "allow" if says_allow else None)

    def test_both_halves_keep_small_output_and_status(self):
        key = "head" + os.urandom(8).hex()
        script = str(HOOKS / "workbench_trim_tests.py")
        first = subprocess.run([sys.executable, script, "--collect", key], input=b"a\r\nb", capture_output=True)
        second = subprocess.run([sys.executable, script, "--status", "3", key, "--filter"], capture_output=True)
        self.assertEqual((first.stdout, first.stderr), (b"", b""))
        self.assertEqual((second.returncode, second.stdout), (3, b"a\r\nb"))
        self.assertFalse(os.path.exists(trim.log_path(key)))

    def test_long_output_keeps_the_log(self):
        key = "tail" + os.urandom(8).hex()
        script = str(HOOKS / "workbench_trim_tests.py")
        data = b"".join(b"%d\n" % i for i in range(500))
        subprocess.run([sys.executable, script, "--collect", key], input=data, check=True)
        self.addCleanup(os.remove, trim.log_path(key))
        out = subprocess.run([sys.executable, script, "--status", "0", key, "--filter"],
                             capture_output=True, check=True).stdout
        self.assertTrue(out.startswith(b"420\n"), out[:20])
        self.assertEqual(Path(trim.log_path(key)).read_bytes(), data)


if __name__ == "__main__":
    unittest.main()
