"""Black-box round trips of Default (PLAN v5.2) through the mode_backup.py command line.
Every run is a real subprocess on a temporary CLAUDE home with no claude CLI, so the plugin step always fails:
Default then exits 1 with exactly that one failure, and everything else must still be parked and restorable."""
import json
import os
import subprocess
import sys
import tempfile
import unicodedata
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "templates" / "basic" / ".claude" / "skills" / "mode-default" / "mode_backup.py"
MODES = ("coding", "document", "research", "data", "design")
LINE = {"type": "command", "command": "상태줄 --표시"}
OFF = {"skills-off/": "skills/", "agents-off/": "agents/", "commands-off/": "commands/"}
NFD = unicodedata.normalize("NFD", "가나")
FILES = {
    "CLAUDE.md": b"\xef\xbb\xbf# \xea\xb7\x9c\xec\xb9\x99\r\nno newline at the end",
    "skills/plain-one/SKILL.md": b"---\nname: plain-one\ndescription: code\n---\n",
    "skills/plain-one/deep/er/blob.bin": bytes(range(256)),
    "skills/plain-one/empty.txt": b"",
    "skills/내 스킬/SKILL.md": "---\nname: 내 스킬\ndescription: 코드 설명\n---\r\n".encode("utf-8"),
    "skills/내 스킬/참고 자료/표 é 🚀.txt": "값".encode("cp949"),
    "skills/%s/SKILL.md" % NFD: b"---\nname: nfd\ndescription: code\n---\n",
    "agents/architect.md": b"---\nname: architect\r\n---\r\n",
    "agents/검토자 é.md": "검토".encode("utf-8"),
    "commands/ship.md": b"ship\n\n",
    "commands/배포 🚀.md": "배포".encode("utf-8"),
    "skills/mode-default/SKILL.md": b"kept",
    "skills/기본/SKILL.md": b"kept",
    "skills/synced/one/SKILL.md": b"kept",
    "skills/.hidden/SKILL.md": b"kept",
}
KEPT = {n for n in FILES if n.startswith(("skills/mode-default/", "skills/기본/", "skills/synced/", "skills/.hidden/"))}
SETTINGS = {"theme": "dark", "statusLine": LINE, "permissions": {"deny": ["Read(**/.env)"]},
            "autoCompactWindow": 200000, "env": {"이름": "값"}}


class DefaultRoundtrip(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        self.env = dict(os.environ, HOME=str(self.base / "home"), USERPROFILE=str(self.base / "home"),
                        WORKBENCH_APP_DATA=str(self.base / "app"), WORKBENCH_CLAUDE_BIN="none-such",
                        PYTHONDONTWRITEBYTECODE="1")
        self.project = self.base / "proj"
        for folder in (self.project, self.base / "home"):
            folder.mkdir()
        self.fill("claude")

    def fill(self, name):
        """A fresh CLAUDE home; subtests use one each."""
        self.root = self.base / name
        self.env["CLAUDE_CONFIG_DIR"] = str(self.root)
        for path, data in FILES.items():
            self.put(path, data)
        self.put(".claude.json", b'{"mcpServers": {}}')
        self.put("settings.json", (json.dumps(SETTINGS, indent=2, ensure_ascii=False) + "\n").encode("utf-8"))

    def put(self, name, data):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)

    def read(self, name):
        return (self.root / name).read_bytes()

    def settings(self):
        return json.loads(self.read("settings.json").decode("utf-8"))

    def tree(self):
        """The user's files by name; the engine's state, the mode file and settings.json are checked apart."""
        names = {p.relative_to(self.root).as_posix(): p for p in self.root.rglob("*") if p.is_file()}
        return {n: p.read_bytes() for n, p in names.items()
                if not n.startswith(("workbench-state/", "mode-backup")) and n not in ("mode", "settings.json", ".claude.json")}

    def mb(self, *args):
        done = subprocess.run([sys.executable, str(SCRIPT), *args, "--claude-dir", str(self.root)], env=self.env,
                              cwd=str(self.project), stdin=subprocess.DEVNULL, capture_output=True, timeout=120)
        try:
            return done.returncode, json.loads(done.stdout.decode("utf-8"))
        except ValueError:
            self.fail("%s: no JSON (exit %s): %r %s" % (args, done.returncode, done.stdout[:300],
                                                       done.stderr.decode("utf-8", "replace")[-1500:]))

    def default(self, conflicts=()):
        code, out = self.mb("reset-to-default")
        self.assertEqual([f["name"] for f in out.get("failed", [])], ["plugins"], out)  # only the missing CLI
        self.assertEqual((code, self.read("mode").strip()), (1, b"default"), out)
        self.assertEqual({c["name"] for c in out["conflicts"]}, set(conflicts), out)
        return out

    def switch(self, mode="coding", conflicts=()):
        code, plan = self.mb("plan-mode", mode, "--save-plan", "--project-dir", str(self.project))
        self.assertEqual(code, 0, plan)
        code, out = self.mb("apply-plan", "--plan", plan["planFile"])
        self.assertEqual({c["name"] for c in out["conflicts"]}, set(conflicts), out)
        self.assertEqual((out["failed"], code), ([], 1 if conflicts else 0), out)
        return out

    def assert_fresh(self):
        tree = self.tree()
        on = {n for n in tree if n.startswith(("skills/", "agents/", "commands/")) or n == "CLAUDE.md"}
        self.assertEqual(on, KEPT)
        self.assertEqual(self.settings(), {k: v for k, v in SETTINGS.items() if k not in ("statusLine", "autoCompactWindow")})
        return tree

    def assert_back(self, files=FILES):
        self.assertEqual(self.tree(), files)
        self.assertEqual(self.settings(), SETTINGS)

    def test_default_moves_every_item_to_its_place_in_the_plan(self):
        self.default()
        tree = self.assert_fresh()
        expected = {}
        for name, data in FILES.items():
            top = name.split("/")[0]
            place = name if name in KEPT else "CLAUDE.md.off" if name == "CLAUDE.md" else name.replace(top, top + "-off", 1)
            expected[place] = data
        self.assertEqual(tree, expected)

    def test_default_then_another_mode_restores_every_file(self):
        self.default()
        self.switch()
        self.assert_back()

    def test_every_mode_brings_back_the_same_bytes(self):
        """A mode may turn a skill or agent off by its own policy; commands, CLAUDE.md and the content never differ."""
        for mode in MODES:
            with self.subTest(mode=mode):
                self.fill("home-" + mode)
                self.default()
                self.switch(mode)
                tree = self.tree()
                self.assertFalse([n for n in tree if n.startswith("commands-off/") or n == "CLAUDE.md.off"])
                back = {}
                for name, data in tree.items():
                    for off, on in OFF.items():
                        if name.startswith(off):
                            name = on + name[len(off):]
                            break
                    self.assertNotIn(name, back)  # never both an on and an off copy
                    back[name] = data
                self.assertEqual(back, FILES)
                self.assertEqual(self.settings(), SETTINGS)

    def test_settings_json_values_return_after_the_round_trip(self):
        # key order may differ: a restored key is appended, which JSON does not care about
        before = self.read("settings.json")
        self.default()
        self.switch()
        self.assertEqual(json.loads(self.read("settings.json").decode("utf-8-sig")),
                         json.loads(before.decode("utf-8-sig")))

    def test_default_twice_keeps_the_first_record(self):
        self.default()
        first = self.tree()
        self.default()
        self.assertEqual(self.assert_fresh(), first)
        self.switch()
        self.assert_back()

    def test_default_twice_also_parks_what_was_added_in_between(self):
        self.default()
        added = {"skills/새 스킬/SKILL.md": b"new code", "agents/new.md": b"new", "commands/new.md": b"new"}
        for name, data in added.items():
            self.put(name, data)
        self.default()
        self.assert_fresh()
        self.switch()
        self.assert_back(dict(FILES, **added))

    def test_default_then_undo(self):
        for mode in (None, b"coding\n"):
            with self.subTest(mode=mode):
                self.fill("undo-%s" % bool(mode))
                if mode:
                    self.put("mode", mode)
                self.default()
                code, out = self.mb("undo-plan")
                self.assertEqual((code, out["failed"], out["conflicts"]), (0, [], []), out)
                self.assert_back()
                path = self.root / "mode"
                self.assertEqual(path.read_bytes().strip() if path.exists() else None, mode and mode.strip())

    def test_a_new_claude_md_is_a_conflict_and_both_copies_stay(self):
        self.default()
        self.put("CLAUDE.md", b"newer\r\n")
        for _ in range(2):  # the record is kept, so it is reported every time
            self.switch(conflicts=["CLAUDE.md"])
            self.assertEqual((self.read("CLAUDE.md"), self.read("CLAUDE.md.off")), (b"newer\r\n", FILES["CLAUDE.md"]))
            code, ver = self.mb("verify")
            self.assertEqual((code, ver["ok"]), (1, False), ver)
        (self.root / "CLAUDE.md").unlink()
        self.switch()
        self.assert_back()

    def test_an_older_claude_md_off_is_not_overwritten(self):
        self.put("CLAUDE.md.off", b"older")
        self.default(conflicts=["CLAUDE.md"])
        self.assertEqual((self.read("CLAUDE.md"), self.read("CLAUDE.md.off")), (FILES["CLAUDE.md"], b"older"))
        self.switch()
        self.assert_back(dict(FILES, **{"CLAUDE.md.off": b"older"}))

    def test_settings_the_user_set_after_default_survive(self):
        for value in ({"type": "command", "command": "새 줄"}, None):  # null is a value too
            with self.subTest(value=value):
                self.fill("set-%s" % bool(value))
                self.default()
                mine = dict(self.settings(), statusLine=value, theme="light", model="내 모델")
                self.put("settings.json", json.dumps(mine, ensure_ascii=False).encode("utf-8"))
                self.switch(conflicts=["settings/statusLine"])
                self.assertEqual(self.settings(), dict(mine, autoCompactWindow=200000))

    def test_a_setting_removed_after_default_stays_removed(self):
        self.default()
        mine = self.settings()
        del mine["theme"]
        self.put("settings.json", json.dumps(mine).encode("utf-8"))
        self.switch()
        self.assertEqual(self.settings(), {k: v for k, v in SETTINGS.items() if k != "theme"})


if __name__ == "__main__":
    unittest.main()
