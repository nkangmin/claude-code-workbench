"""mode-pick/tool_matcher.py: four classes, badges, allow list, --out shape, and the 8 steps of PICK.md."""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

PICK = Path(__file__).resolve().parents[1] / "setup" / "skills" / "mode-pick"
REGISTRY = json.loads((PICK / "trusted_registry.json").read_text(encoding="utf-8"))


def write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


class Matcher(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.tmp = Path(temp.name)
        root = self.tmp / "plugins" / "marketplaces" / "claude-plugins-official"
        write(root / ".claude-plugin" / "marketplace.json",
              json.dumps({"plugins": [{"name": "feature-dev", "source": "./plugins/feature-dev"}]}))
        # both .mcp.json shapes, and one tied to its plugin folder
        servers = {"context7": {"mcpServers": {"context7": {"type": "http", "url": "https://example.invalid/mcp"}}},
                   "github": {"github": {"type": "http", "url": "https://api.githubcopilot.com/mcp/",
                                         "headers": {"Authorization": "Bearer ${GH_TOKEN}"}}},
                   "gitlab": {"gitlab": {"command": "bun", "args": ["${CLAUDE_PLUGIN_ROOT}"]}}}
        for name, value in servers.items():
            write(root / "external_plugins" / name / ".mcp.json", json.dumps(value))
        write(root / "plugins" / "mcp-server-dev" / "skills" / "build-mcp-server" / "SKILL.md",
              "---\ndescription: Build a server\n---\n")

    def run_match(self, *args):
        out = self.tmp / "extra.json"
        done = subprocess.run([sys.executable, str(PICK / "tool_matcher.py"), "coding", *args,
                               "--claude-dir", str(self.tmp), "--out", str(out)], capture_output=True, timeout=60)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        return json.loads(done.stdout.decode("utf-8")), json.loads(out.read_text(encoding="utf-8"))

    def test_first_party_only_without_allow(self):
        result, extra = self.run_match("build", "review")
        self.assertEqual(set(extra), {"install", "mcp", "skills"})
        self.assertEqual([i["id"] for i in extra["install"]], ["feature-dev@claude-plugins-official"])
        self.assertEqual(set(extra["install"][0]), {"id", "official", "description"})
        self.assertEqual(extra["mcp"], [])
        self.assertEqual([s["name"] for s in extra["skills"]], ["build-mcp-server"])
        self.assertTrue(Path(extra["skills"][0]["source"]).is_absolute())
        self.assertTrue(extra["skills"][0]["description"])
        self.assertIn("gitlab", result["missing"])

    def test_allow_and_exclude(self):
        result, extra = self.run_match("build", "review", "--allow", "context7", "--allow", "github",
                                       "--exclude", "feature-dev", "--exclude", "build-mcp-server")
        self.assertEqual((extra["install"], extra["skills"]), ([], []))
        self.assertEqual([m["name"] for m in extra["mcp"]], ["context7", "github"])
        self.assertEqual(set(extra["mcp"][0]), {"name", "config", "description"})
        self.assertTrue(extra["mcp"][0]["description"])
        self.assertEqual(result["mcp"][0]["trust"], "비공식·인기")  # context7 name, another host
        github = result["mcp"][1]
        self.assertEqual(github["login"]["env"], ["GH_TOKEN"])
        self.assertEqual((github["type"], github["trust"]), ("MCP", "공식 인증"))
        self.assertIn("코드 리뷰", github["why"])

    def test_official_badge_needs_the_recorded_source(self):
        sys.path.insert(0, str(PICK))
        self.addCleanup(sys.path.remove, str(PICK))
        from tool_matcher import from_vendor
        host, npm = {"host": "gitlab.com"}, {"npm": "@playwright/mcp"}
        self.assertTrue(from_vendor(host, {"url": "https://gitlab.com/api/v4/mcp"}))
        self.assertTrue(from_vendor(npm, {"command": "npx", "args": ["-y", "@playwright/mcp@latest"]}))
        for expected, config in ((host, {"url": "http://gitlab.com/x"}), (host, {"url": "https://gitlab.com.evil.invalid"}),
                                 (host, {"command": "npx", "args": ["gitlab.com"]}), (None, {"url": "https://gitlab.com"}),
                                 (npm, {"command": "npx", "args": ["@playwright/mcp-evil"]}),
                                 (npm, {"command": "npx", "args": ["--registry=x", "@playwright/mcp"]}),
                                 (npm, {"command": "node", "args": ["@playwright/mcp"]})):
            self.assertFalse(from_vendor(expected, config), config)

    def test_all_classes_reported_and_local_listed(self):
        result, _ = self.run_match("test")
        self.assertEqual([result[k] for k in ("plugins", "mcp", "skills", "local_skills")], ["없음"] * 4)
        project = self.tmp / "project"
        for folder in (self.tmp / "skills" / "a", self.tmp / "skills-off" / "b", project / ".claude" / "skills" / "c"):
            write(folder / "SKILL.md", "---\ndescription: d\n---\n")
        result, _ = self.run_match("test", "--project", str(project))
        self.assertEqual([(s["name"], s["trust"]) for s in result["local_skills"]],
                         [("a", "로컬"), ("b", "로컬"), ("c", "로컬")])

    def test_registry_covers_every_category(self):
        taxonomy = json.loads((PICK / "taxonomy.json").read_text(encoding="utf-8"))
        for layer in ("mcp", "skills"):
            for mode, categories in taxonomy.items():
                self.assertEqual(set(REGISTRY[layer][mode]), {c["id"] for c in categories}, (layer, mode))
                for names in REGISTRY[layer][mode].values():
                    self.assertTrue(set(names) <= set(REGISTRY["info"][layer]), names)


class PickSteps(unittest.TestCase):
    def test_eight_steps_in_order(self):
        text = (PICK / "PICK.md").read_text(encoding="utf-8")
        headings = [line.split(".")[0] for line in text.splitlines() if line.startswith("### ")]
        self.assertEqual(headings, ["### %d" % n for n in range(1, 9)])
        self.assertLess(text.index("Apply this plan?"), text.index("PICK save MODE"))
        for needed in ("SESSION_NOTES.md", "auth_check.py", "claude auth login", "MB verify",
                       "지금 새 세션을 열어주세요."):
            self.assertIn(needed, text)


if __name__ == "__main__":
    unittest.main()
