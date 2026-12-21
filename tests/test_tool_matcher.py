"""mode-pick/tool_matcher.py: tiers, allow list, unlisted plugins, save-after-apply order."""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

PICK = Path(__file__).resolve().parents[1] / "setup" / "skills" / "mode-pick"


class Matcher(unittest.TestCase):
    def run_match(self, *args, listed=True):
        with tempfile.TemporaryDirectory() as tmp:
            if listed:
                folder = Path(tmp, "plugins", "marketplaces", "claude-plugins-official", ".claude-plugin")
                folder.mkdir(parents=True)
                (folder / "marketplace.json").write_text(json.dumps({"plugins": [
                    {"name": "feature-dev", "source": "./plugins/feature-dev"},
                    {"name": "context7", "source": "./external_plugins/context7"}]}), encoding="utf-8")
            out = Path(tmp, "extra.json")
            done = subprocess.run([sys.executable, str(PICK / "tool_matcher.py"), "coding", "build", *args,
                                   "--claude-dir", tmp, "--out", str(out)], capture_output=True)
            self.assertEqual(done.returncode, 0, done.stdout)
            return json.loads(done.stdout), json.loads(out.read_text(encoding="utf-8"))

    def test_third_party_is_not_installed_without_allow(self):
        result, extra = self.run_match()
        self.assertEqual([i["id"] for i in extra["install"]], ["feature-dev@claude-plugins-official"])
        self.assertEqual([i["tier"] for i in result["ask"]], [2])

    def test_allow_installs_the_checked_item(self):
        _, extra = self.run_match("--allow", "context7")
        self.assertEqual(len(extra["install"]), 2)

    def test_nothing_known_installs_nothing(self):
        result, extra = self.run_match(listed=False)
        self.assertEqual(extra["install"], [])
        self.assertEqual(result["missing"], ["feature-dev", "context7"])


class Order(unittest.TestCase):
    def test_pick_saves_only_after_apply(self):
        text = (PICK / "PICK.md").read_text(encoding="utf-8")
        self.assertLess(text.index("Apply this plan?"), text.index("PICK save MODE"))


if __name__ == "__main__":
    unittest.main()
