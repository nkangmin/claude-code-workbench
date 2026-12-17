"""Unbroken-blob reads, more git/compose log commands, and cleanup of old trim logs."""
import base64
import json
import os
import random
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

HOOKS = Path(__file__).resolve().parent.parent / "setup" / "hooks"
sys.dont_write_bytecode = True
sys.path.insert(0, str(HOOKS))
import workbench_read_guard as guard  # noqa: E402
import workbench_state as state  # noqa: E402
import workbench_trim_tests as trim  # noqa: E402

OLD = time.time() - 15 * 86400


def folder(case):
    path = Path(tempfile.mkdtemp())
    case.addCleanup(shutil.rmtree, path, True)
    return path


class Unbroken(unittest.TestCase):
    def setUp(self):
        self.root = folder(self)
        self.random = random.Random(1)

    def why(self, name, data):
        (self.root / name).write_bytes(data)
        self.assertGreater(len(data), guard.DENSE_LIMIT, name)
        return guard.reason({"file_path": str(self.root / name)})

    def noise(self, size):
        return bytes(self.random.getrandbits(8) for _ in range(size))

    def test_blobs_are_refused(self):
        minified = json.dumps([{"id": i, "v": self.random.random()} for i in range(600)],
                              separators=(",", ":")).encode()[:19000]
        for name, data in (("b64.txt", base64.b64encode(self.noise(11000))),
                           ("hex.dat", self.noise(8000).hex().encode()),
                           ("min.json.txt", minified),
                           ("lines.txt", b"\n".join(base64.b64encode(self.noise(300)) for _ in range(40)))):
            self.assertIn("unbroken strings", self.why(name, data), name)

    def test_ordinary_text_passes(self):
        def lines(make):
            return "\n".join(make(i) for i in range(2000)).encode("utf-8")[:19000]

        def chars(first, last, count):
            return "".join(chr(self.random.randrange(first, last)) for _ in range(count))

        nested = json.dumps([{"id": i, "name": "item %d" % i, "score": self.random.random()}
                             for i in range(600)], indent=2).encode()[:19000]
        cases = {
            "ko.txt": lines(lambda i: "%d번 문단은 훅이 큰 파일을 통째로 읽지 않도록 안내하는 설명입니다. " % i + chars(0xAC00, 0xD7A4, 9)),
            "ko-nospace.txt": chars(0xAC00, 0xD7A4, 6000).encode("utf-8"),
            "cjk.txt": lines(lambda i: chars(0x4E00, 0x9FFF, 120) + "。"),
            "kana.txt": lines(lambda i: chars(0x3041, 0x3097, 90) + "、"),
            "notes.markdown": lines(lambda i: "- item %d: see [docs](https://example.com/%s) `code_%d`" % (i, "a" * 60, i)),
            "links.rst": lines(lambda i: "https://example.com/%s/%d" % ("p" * 120, i)),
            "pretty.json.txt": nested,
            "code.txt": Path(guard.__file__).read_bytes().ljust(13000, b"\n")[:19000],
            "half.txt": (b"x" * 250 + b"\n") * 30 + b"some ordinary words here\n" * 300,
        }
        for name, data in cases.items():
            self.assertNotIn("unbroken strings", self.why(name, data) or "", name)
        blob = base64.b64encode(self.noise(11000))
        self.assertIsNone(self.why("a.py", blob))  # source is never called a blob
        self.assertIsNone(self.why("noext", b"%PDF-1.7" + blob))


class Kinds(unittest.TestCase):
    def test_capped(self):
        for command in ("git -C sub log", "git -C sub diff HEAD~1", 'git -C "C:/My Repo" log', "git -C 'a b' show",
                        "git --no-pager -C a -C b log", "git show", "git show HEAD~2 -- a.py", "git -C x show abc123",
                        "docker compose logs", "docker compose logs -t web"):
            self.assertEqual(trim.log_kind(command), "tail" if command.startswith("docker") else "head", command)

    def test_left_alone(self):
        for command in ("git -C sub log -n 3", "git -C sub log -5", "git -C sub log --max-count=2",
                        "git -C sub diff --stat", "git -C sub diff --name-only", "git -C sub status --porcelain", "git -C log",
                        "git -C", "git -c core.pager=x log", "git show --stat", "git show --name-only HEAD",
                        "git show --no-patch", "git show -s", "git show HEAD:a.bin", "git show :0:a.py",
                        'git show "HEAD:a b.txt"', "git -C x show HEAD:f", "git show --output=x",
                        'git log "open', "git -C 'a b log", "git -C a;rm log", 'git -C "$HOME" log',
                        "git -C sub log | cat", "docker compose logs -f", "docker compose logs --follow web",
                        "docker compose logs --tail 5", "docker compose logs --tail=5 web",
                        "docker compose logs -n 5", "docker compose logs -tf", "docker compose ps",
                        "docker compose up"):
            self.assertIsNone(trim.log_kind(command), command)


class Permission(unittest.TestCase):
    def setUp(self):
        self.dir = folder(self)

    def run_hook(self, command, mode="default", **rules):
        (self.dir / "settings.json").write_text(json.dumps({"permissions": rules}), encoding="utf-8")
        env = dict(os.environ, CLAUDE_CODE_ENTRYPOINT="cli", CLAUDE_CONFIG_DIR=str(self.dir),
                   CLAUDE_PROJECT_DIR=str(self.dir), WORKBENCH_DISABLED_HOOKS="")
        data = {"permission_mode": mode, "cwd": str(self.dir), "tool_input": {"command": command}}
        out = subprocess.run([sys.executable, str(HOOKS / "workbench_trim_tests.py")], env=env,
                             input=json.dumps(data).encode(), capture_output=True, check=True).stdout
        return json.loads(out)["hookSpecificOutput"] if out else None

    def test_a_rule_for_the_short_form_grants_nothing_else(self):
        rules = ["Bash(git log:*)", "Bash(git show:*)", "Bash(docker logs:*)"]
        for command in ("git -C elsewhere log", "git -C elsewhere show", "git --no-pager log", "docker compose logs"):
            for rule in rules:
                self.assertFalse(trim.rule_matches(rule, command), (rule, command))
            self.assertIsNone(self.run_hook(command, allow=rules), command)

    def test_the_real_command_is_what_must_be_allowed(self):
        if trim.managed(str(self.dir)):
            self.skipTest("managed policy")
        out = self.run_hook("git -C sub log", allow=["Bash(git -C sub log:*)"])
        self.assertEqual(out["permissionDecision"], "allow")
        self.assertIn("; git -C sub log 2>&1 | ", out["updatedInput"]["command"])
        self.assertIsNone(self.run_hook("git -C sub log", allow=["Bash"], deny=["Bash(git -C *)"]))

    def test_quoted_paths_are_never_auto_allowed(self):
        command = 'git -C "My Repo" log'
        self.assertIsNone(self.run_hook(command, allow=["Bash"]))
        out = self.run_hook(command, mode="bypassPermissions")
        self.assertNotIn("permissionDecision", out)
        self.assertIn("; %s 2>&1 | " % command, out["updatedInput"]["command"])


class OldLogs(unittest.TestCase):
    OURS = ("workbench-0123456789abcdef.log", "workbench-head0123456789abcdef.log",
            "workbench-tail0123456789abcdef.log")
    OTHERS = ("workbench-abc.log", "workbench-mid0123456789abcdef.log", "workbench-0123456789abcdef.log.bak",
              "xworkbench-0123456789abcdef.log", "workbench-FEDCBA9876543210.log", "other.log", "context-s1")

    def put(self, path, mtime=OLD):
        path.write_bytes(b"1")
        os.utime(path, (mtime, mtime))

    def test_only_old_trim_logs_once_a_day(self):
        temp, own = folder(self), folder(self)
        for name in self.OURS + self.OTHERS:
            self.put(temp / name)
        self.put(temp / "workbench-ffffffffffffffff.log", time.time())
        (temp / "workbench-eeeeeeeeeeeeeeee.log").mkdir()
        os.utime(temp / "workbench-eeeeeeeeeeeeeeee.log", (OLD, OLD))
        keep = sorted(self.OTHERS + ("workbench-ffffffffffffffff.log", "workbench-eeeeeeeeeeeeeeee.log"))
        with mock.patch.object(state.tempfile, "gettempdir", return_value=str(temp)):
            state.gc(str(own))
            self.assertEqual(sorted(os.listdir(temp)), keep)
            self.put(temp / self.OURS[0])
            state.gc(str(own))
            self.assertTrue((temp / self.OURS[0]).exists())
            state.gc(str(own), now=time.time() - 1)  # stamp slightly ahead of the clock
        self.assertTrue((temp / self.OURS[0]).exists())

    def test_links_are_not_followed_or_removed(self):
        temp, own, outside = folder(self), folder(self), folder(self)
        self.put(outside / "target")
        try:
            os.symlink(outside / "target", temp / self.OURS[0])
        except (OSError, NotImplementedError):
            self.skipTest("no symlink permission")
        with mock.patch.object(state.tempfile, "gettempdir", return_value=str(temp)):
            state.gc(str(own), now=time.time() + 30 * 86400)
        self.assertTrue((temp / self.OURS[0]).is_symlink())
        self.assertTrue((outside / "target").exists())

    def test_names_the_trim_hook_makes_are_matched(self):
        for kind in ("", "head", "tail"):
            name = os.path.basename(trim.log_path(trim.wrap("x", kind).split("--collect ")[1].split(";")[0]))
            self.assertTrue(state.TRIM_LOG.fullmatch(name), name)


if __name__ == "__main__":
    unittest.main()
