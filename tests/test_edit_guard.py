"""Edit guard: scope from the environment or .claude/edit-scope.json."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HOOK = Path(__file__).resolve().parent.parent / "setup" / "hooks" / "workbench_edit_guard.py"
OWN = ("WORKBENCH_READONLY", "WORKBENCH_OWNED_FILES", "WORKBENCH_DISABLED_HOOKS", "CLAUDE_PROJECT_DIR")


class EditGuard(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.base = Path(folder.name)
        self.root = self.base / "project"
        (self.root / "src" / "sub").mkdir(parents=True)
        (self.base / "outside").mkdir()

    def run_hook(self, path, cwd=None, raw=None, tool="Edit", **env):
        key = "notebook_path" if tool == "NotebookEdit" else "file_path"
        payload = {"tool_name": tool, "cwd": str(cwd or self.root), "tool_input": {key: str(path)}}
        clean = {k: v for k, v in os.environ.items() if k not in OWN}
        clean.update({"CLAUDE_PROJECT_DIR": str(self.root), "WORKBENCH_LANG": "en"}, **env)
        done = subprocess.run([sys.executable, str(HOOK)], env=clean, capture_output=True, check=True,
                              input=json.dumps(payload).encode() if raw is None else raw)
        self.assertEqual(done.stderr, b"")
        if not done.stdout:
            return None
        out = json.loads(done.stdout)["hookSpecificOutput"]
        self.assertEqual(out["permissionDecision"], "deny")
        return out["permissionDecisionReason"]

    def test_settings_that_could_disable_hooks_stay_locked_while_scoped(self):
        for name in ("settings.json", "settings.local.json", "SETTINGS.json"):
            path = self.root / ".claude" / name
            self.assertIsNone(self.run_hook(path))
            self.assertIsNotNone(self.run_hook(path, WORKBENCH_OWNED_FILES="**"), name)

    def scope(self, content):
        path = self.root / ".claude" / "edit-scope.json"
        path.parent.mkdir(exist_ok=True)
        path.write_text(content if isinstance(content, str) else json.dumps(content), encoding="utf-8")
        return path

    def test_no_scope_is_silent(self):
        for path in ("src/a.py", self.base / "outside" / "a.py", ".claude/edit-scope.json"):
            self.assertIsNone(self.run_hook(path), path)
        self.assertIsNone(self.run_hook("a", raw=b"junk"))
        self.assertIsNone(self.run_hook("a", WORKBENCH_READONLY="0", WORKBENCH_OWNED_FILES=" , "))

    def test_readonly_and_disabled(self):
        for tool in ("Edit", "Write", "MultiEdit", "NotebookEdit"):
            reason = self.run_hook("a.py", tool=tool, WORKBENCH_READONLY="1")
            self.assertIn("read-only", reason)
            self.assertIn("읽기 전용", self.run_hook("a.py", tool=tool, WORKBENCH_READONLY="1", WORKBENCH_LANG="ko"))
        self.assertIsNotNone(self.run_hook("a", raw=b"junk", WORKBENCH_READONLY="1"))
        for off in ("editguard", "all"):
            self.assertIsNone(self.run_hook("a.py", WORKBENCH_READONLY="1", WORKBENCH_DISABLED_HOOKS=off))

    def test_owned_files(self):
        owned = os.pathsep.join(["src/*.py", "docs"]) + ",tests\\**\\*.py, ./app/[id]/page.tsx"
        for path in ("src/a.py", self.root / "src" / "a.py", "docs/x/y.md", "tests/t.py", "tests/a/b/t.py",
                     "app/[id]/page.tsx"):
            self.assertIsNone(self.run_hook(path, WORKBENCH_OWNED_FILES=owned), path)
        for path in ("a.py", "src/sub/a.py", "src/a.pyc", "docsx/a.md", "src/../a.py", "../outside/a.py",
                     self.base / "outside" / "a.py"):
            self.assertIsNotNone(self.run_hook(path, WORKBENCH_OWNED_FILES=owned), path)
        self.assertIsNotNone(self.run_hook("b.ipynb", tool="NotebookEdit", WORKBENCH_OWNED_FILES=owned))

    def test_project_dir_wins_over_a_subfolder_cwd(self):
        sub = self.root / "src"
        self.assertIsNone(self.run_hook(sub / "a.py", cwd=sub, WORKBENCH_OWNED_FILES="src/a.py"))
        self.assertIsNone(self.run_hook("a.py", cwd=sub, WORKBENCH_OWNED_FILES="src/a.py"))
        self.scope({"deny": ["src"]})
        self.assertIsNotNone(self.run_hook("a.py", cwd=sub))
        self.assertIsNotNone(self.run_hook("a.py", cwd=sub, CLAUDE_PROJECT_DIR=""))  # scope found above

    def test_scope_file(self):
        scope = self.scope({"allow": ["src/**"], "deny": ["src/sub", "**/*.key"]})
        self.assertIsNone(self.run_hook("src/a.py"))
        for path in ("a.py", "src/sub/a.py", "src/b.key", "../outside/a.py"):
            self.assertIsNotNone(self.run_hook(path), path)
        self.assertIsNotNone(self.run_hook("src/a.py", WORKBENCH_OWNED_FILES="src/b.py"))
        self.scope({"deny": ["secret.txt"]})
        self.assertIsNone(self.run_hook("a.py"))
        self.assertIsNotNone(self.run_hook("secret.txt"))
        self.assertIsNotNone(self.run_hook("../outside/a.py"))
        for path in (scope, ".claude/edit-scope.json", "src/../.claude/edit-scope.json"):
            self.assertIn("cannot be edited", self.run_hook(path), path)
        self.assertIn("cannot be edited", self.run_hook(scope, WORKBENCH_OWNED_FILES="**"))

    def test_scope_file_cannot_be_created_under_an_environment_scope(self):
        self.assertIsNotNone(self.run_hook(".claude/edit-scope.json", WORKBENCH_OWNED_FILES="**"))

    def test_malformed_scope_denies(self):
        for content in ("{", "[]", {"alow": []}, {"allow": "src"}, {"deny": [1]}, {"deny": ["/etc/x"]},
                        {"deny": ["C:/x"]}):
            self.scope(content)
            self.assertIn("malformed", self.run_hook("src/a.py") or "", content)

    @unittest.skipUnless(os.name == "nt", "Windows paths")
    def test_windows_spellings(self):
        self.scope({"deny": ["src/Secret.txt"]})
        for path in ("SRC/secret.TXT", "src\\secret.txt", "src/secret.txt.", "src/secret.txt::$DATA"):
            self.assertIsNotNone(self.run_hook(path), path)
        self.assertIsNone(self.run_hook(str(self.root / "src" / "a.py").upper()))

    def test_link_escape(self):
        link = self.root / "src" / "link"
        if os.name == "nt":
            import _winapi
            _winapi.CreateJunction(str(self.base / "outside"), str(link))
            self.addCleanup(os.rmdir, str(link))
        else:
            os.symlink(str(self.base / "outside"), str(link))
        self.assertIsNotNone(self.run_hook("src/link/new.py", WORKBENCH_OWNED_FILES="src/**"))


if __name__ == "__main__":
    unittest.main()
