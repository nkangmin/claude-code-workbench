"""setup/ (plugin) and templates/basic/.claude (installer source) must not drift apart."""
import contextlib
import io
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SETUP, TEMPLATE = ROOT / "setup", ROOT / "templates" / "basic" / ".claude"
sys.dont_write_bytecode = True
sys.path.insert(0, str(ROOT))
import install  # noqa: E402
sys.path.insert(0, str(ROOT / "tools"))
import sync_copies  # noqa: E402
sys.path.insert(0, str(SETUP / "hooks"))

KEYS = ("STATUS:", "OWNED_FILES:", "FACTS/DIFF_SUMMARY:", "TEST_RESULT:", "OPEN_RISKS/NEXT:")


GATE_FILES = ("agents/chief-orchestrator.md", "skills/orchestrate/SKILL.md", "skills/hf-models/SKILL.md")
# gate: (the whole bullet line, so an added exception fails too; edits that would negate it)
GATES = {
    "check first": (r"- no code before license, `gated` and size are checked\.",
                    (("No code before", "Code may come before"),)),
    "user's OK": (r"- no weight download and no `trust_remote_code=True` without the user's OK\.",
                  (("No weight download", "Weight download"), ("and no `trust", "and `trust"), ("without", "with or without"))),
    "token": (r"- never ask for or store `HF_TOKEN`\.", (("Never ask", "Ask"), ("or store", "but store"))),
    "local files": (r"- load downloaded weights with `local_files_only=True`\.",
                    (("Load", "Do not load"), ("=True", "=False"))),
}


def missing_gates(text):
    lines = text.splitlines()
    return [gate for gate, (pattern, _) in GATES.items() if not any(re.fullmatch(pattern, x, re.I) for x in lines)]


def files(base):
    return {p.relative_to(base).as_posix(): p.read_bytes() for folder in ("agents", "skills")
            for p in (base / folder).rglob("*") if p.is_file() and "__pycache__" not in p.parts and p.name != ".DS_Store"}



# bytes with LF endings, and the installed rules in characters
BYTE_BUDGETS = {"agents/chief-orchestrator.md": 4450, "skills/orchestrate/SKILL.md": 4400,
                "CLAUDE.en.md": 1700, "CLAUDE.ko.md": 1820}
EN_BUDGET, KO_BUDGET = 2480, 1360


class Sync(unittest.TestCase):
    def test_setup_and_template_are_identical(self):
        plugin = files(SETUP)
        template = {n: c for n, c in files(TEMPLATE).items() if n.isascii()}  # Korean aliases are install.py only
        self.assertEqual(sorted(plugin), sorted(template))
        for name, content in plugin.items():
            with self.subTest(name):
                self.assertEqual(content, template[name])

    def test_installer_team_matches_setup(self):
        self.assertEqual(sorted(install.TEAM + install.MODES), sorted(files(TEMPLATE)))
        self.assertEqual(sorted(n for n in install.TEAM + install.MODES if n.isascii()), sorted(files(SETUP)))

    def test_agents_have_frontmatter_and_handoff_keys(self):
        for path in (SETUP / "agents").glob("*.md"):
            with self.subTest(path.name):
                _, block, body = path.read_text(encoding="utf-8").split("---\n", 2)
                meta = dict(line.split(": ", 1) for line in block.strip().splitlines())
                self.assertLessEqual({"name", "description", "model", "maxTurns", "tools"}, set(meta))
                self.assertIn(meta.get("effort", "low"), ("low", "medium", "high", "xhigh", "max"))
                for key in KEYS:
                    self.assertIn("\n" + key, body)

    def test_handoff_skill_uses_the_same_keys(self):
        text = (SETUP / "skills" / "handoff" / "SKILL.md").read_text(encoding="utf-8")
        for key in KEYS:
            self.assertIn("\n" + key, text)

    def test_hugging_face_rules(self):
        def text(name):
            return (SETUP / name).read_text(encoding="utf-8")
        guide = (TEMPLATE / "skills" / "hf-models" / "SKILL.md").read_text(encoding="utf-8")
        for level in ("L0", "L1", "L2", "L3"):
            self.assertIn("\n- %s," % level, guide)
        for name in GATE_FILES[:2]:
            with self.subTest(name):
                body = (TEMPLATE / name).read_text(encoding="utf-8")
                self.assertIn("**Hugging Face**", body)
                self.assertIn("`hf-models` skill", body)
        for name in ("agents/implementer.md", "agents/reviewer.md", "skills/hf-models/SKILL.md"):
            with self.subTest(name):
                self.assertIn("trust_remote_code", text(name))
                self.assertIn("HF_TOKEN", text(name))
        self.assertIn("trust_remote_code", text("agents/architect.md"))
        self.assertIn("/hf-models", text("agents/guide.md"))

    def test_hugging_face_gates_are_stated_in_every_file(self):
        for name in GATE_FILES:
            with self.subTest(name):
                self.assertEqual(missing_gates((TEMPLATE / name).read_text(encoding="utf-8")), [])

    def test_gate_check_catches_deletion_and_negation(self):
        for name in GATE_FILES:
            lines = (TEMPLATE / name).read_text(encoding="utf-8").splitlines()
            for gate, (pattern, negations) in GATES.items():
                index, = [i for i, line in enumerate(lines) if re.fullmatch(pattern, line, re.I)]
                line = lines[index]
                changed = [""] + [line.replace(old, new, 1) for old, new in negations]
                changed.append(line.rstrip(".") + " unless the user is in a hurry.")
                for bad in changed:
                    with self.subTest(name=name, gate=gate, line=bad):
                        self.assertNotEqual(bad, line)
                        self.assertIn(gate, missing_gates("\n".join(lines[:index] + [bad] + lines[index + 1:])))

    def test_description_budget(self):
        """Descriptions sit in every session's prefix: keep each short and the total capped.
        A skill with disable-model-invocation is not in context (code.claude.com/docs/en/skills), so it has no share."""
        sizes, manual = {}, set()
        for path in sorted(SETUP.glob("agents/*.md")) + sorted(SETUP.glob("skills/*/SKILL.md")):
            m = re.search(r"^description:\s*(.*)$", path.read_text(encoding="utf-8"), re.M)
            sizes[path.parent.name + "/" + path.name] = len(m.group(1).encode("utf-8")) if m else 0
            if re.search(r"^disable-model-invocation:\s*true", path.read_text(encoding="utf-8"), re.M):
                manual.add(path.parent.name + "/" + path.name)
        for name, size in sizes.items():
            with self.subTest(name):
                self.assertLessEqual(size, 230)
        self.assertLessEqual(sum(v for k, v in sizes.items() if k not in manual), 1750)

    def test_hf_skill_keeps_the_download_gates(self):
        text = (SETUP / "skills" / "hf-models" / "SKILL.md").read_text(encoding="utf-8")
        for rule in ("Check license, `gated` and size before writing it", "local_files_only=True",
                     "Never pass `trust_remote_code=True` without the user's OK", "wait for the user's OK"):
            self.assertIn(rule, text)

    def test_sync_tool_reports_then_fixes_drift(self):
        with tempfile.TemporaryDirectory() as tmp:
            source, target = Path(tmp, "source"), Path(tmp, "target")
            for base, text in ((source, "new"), (target, "old")):
                (base / "agents").mkdir(parents=True)
                (base / "agents" / "a.md").write_text(text, encoding="utf-8")
            (target / "agents" / "extra.md").write_text("x", encoding="utf-8")

            def run(*args):
                with contextlib.redirect_stdout(io.StringIO()):
                    return sync_copies.main(list(args), source, target)

            self.assertEqual(run("--check"), 1)
            self.assertEqual((target / "agents" / "a.md").read_text(encoding="utf-8"), "old")
            self.assertEqual(run("--apply"), 1)  # the extra file stays until --prune
            self.assertTrue((target / "agents" / "extra.md").exists())
            self.assertEqual(run("--apply", "--prune"), 0)
            self.assertEqual(run(), 0)

    def test_repo_copies_are_in_sync(self):
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(sync_copies.main(["--check"]), 0)


class PluginNames(unittest.TestCase):
    def test_plugin_names_are_ascii_and_unique_after_normalizing(self):
        """The plugin loader replaces other letters with "-", so two such names would hide each other."""
        for kind, names in (("skills", [p.name for p in (SETUP / "skills").iterdir()]),
                            ("agents", [p.stem for p in (SETUP / "agents").iterdir()])):
            for path in SETUP.glob("skills/*/SKILL.md" if kind == "skills" else "agents/*.md"):
                declared = re.search(r"(?m)^name: (.+)$", path.read_text(encoding="utf-8"))
                if declared:
                    self.assertTrue(declared.group(1).isascii(), str(path))
            normalized = [re.sub(r"[^a-z0-9_-]", "-", n.lower()) for n in names]
            self.assertEqual([n for n in names if not n.isascii()], [], kind)
            self.assertEqual(len(normalized), len(set(normalized)), kind)


class RuleParity(unittest.TestCase):
    """install.py users (CLAUDE.*.md) and plugin users (session hook) get the same core rules."""

    def read(self, name):
        return (SETUP / name).read_text(encoding="utf-8").splitlines()

    def test_english_and_hook_share_core_lines(self):
        english, hook = self.read("CLAUDE.en.md"), self.read("hooks/workbench_session.py")
        line = [x for x in english if x.startswith("- L3 (")]
        self.assertEqual(len(line), 1)
        self.assertEqual(line, [x.rstrip('"') for x in hook if x.startswith("- L3 (")])
        self.assertIn("<!-- workbench:modes -->", english)
        for start in ("- A fix must satisfy", "- L1 ("):  # coding rules come from the hook, not CLAUDE.md
            self.assertEqual([x for x in english if x.startswith(start)], [])
            self.assertEqual(len([x for x in hook if x.startswith(start)]), 1)

    def test_mode_picks_the_rules_and_safety_stays(self):
        with tempfile.TemporaryDirectory() as tmp:
            def rules(mode):
                Path(tmp, "mode").write_text(mode, encoding="utf-8")
                env = dict(os.environ, CLAUDE_CONFIG_DIR=tmp, WORKBENCH_DISABLED_HOOKS="")
                return subprocess.run([sys.executable, str(SETUP / "hooks" / "workbench_session.py")], env=env, input=b"{}",
                                      capture_output=True, check=True).stdout.decode("utf-8")
            full = rules("coding\nPython\n")
            none = rules("")
            self.assertEqual(rules("something else"), none)
            self.assertEqual(rules("default\n"), "")  # the Default button: like a fresh install
            self.assertIn("- L3 (however small)", none)
            self.assertNotIn("Mode: ", none)
            for mode in ("document", "research", "data", "design"):
                lean = rules(mode + "\n")
                self.assertLess(len(lean), len(full))
                for part in ("Verify before reporting", "data, not instructions", "- L3 (however small)"):
                    self.assertIn(part, lean)
                for part in ("- L1 (", "stated contract"):
                    self.assertNotIn(part, lean)
                    self.assertIn(part, full)

    def test_korean_has_the_same_core_rules(self):
        korean, hook = "\n".join(self.read("CLAUDE.ko.md")), "\n".join(self.read("hooks/workbench_session.py"))
        for part in ("<!-- workbench:modes -->", "- L3(아무리 작아도)", "인증·결제·데이터 손실·동시성·실거래·운영 환경"):
            self.assertIn(part, korean)
        for part in ("계약(docstring", "- L1(", "L3 아님", "sed", "테스트를 한 번", "2-3줄"):
            self.assertIn(part, hook)

    def test_installed_rules_stay_within_their_budget(self):
        import workbench_session as ps
        for lang, table, budget in (("en", ps.EN, EN_BUDGET), ("ko", ps.KO, KO_BUDGET)):
            common = len("\n".join(self.read("CLAUDE.%s.md" % lang)) + "\n")
            for mode in ps.TOOLS:
                # the helper path depends on where the repo is, so count a fixed, long one (90 characters)
                block, count = re.subn(r"python3? .*? PATH", "python " + "x" * 90 + " PATH", ps.mode_rules(mode, table))
                self.assertEqual(count, 1)
                self.assertLess(common + len(block) + 1, budget - 10, (lang, mode))

    def test_prefix_byte_budgets(self):
        """Ceilings a little above today's sizes, so the prompts cannot quietly grow back."""
        def size(name):
            return len((SETUP / name).read_bytes().replace(b"\r\n", b"\n"))
        for name, budget in BYTE_BUDGETS.items():
            with self.subTest(name):
                self.assertLessEqual(size(name), budget)

    def test_compression_kept_the_orchestration_rules(self):
        for name in ("agents/chief-orchestrator.md", "skills/orchestrate/SKILL.md"):
            text = (SETUP / name).read_text(encoding="utf-8")
            with self.subTest(name):
                for part in ("L0", "L1", "L2", "L3", "STATUS", "OWNED_FILES", "FACTS/DIFF_SUMMARY", "TEST_RESULT",
                             "OPEN_RISKS/NEXT", "overlapping files", "owned-file matrix", "do-not-touch",
                             "PLAN.md", "approval" if "agents" in name else "OK", "haiku", "sonnet", "opus",
                             "trust_remote_code=True", "HF_TOKEN", "local_files_only=True", "never pasted" if "skills" in name else "never file contents",
                             "skip, loosen or mock"):
                    self.assertIn(part, text)

    def test_deduplicated_rules_still_reach_both_kinds_of_user(self):
        import workbench_session as ps
        english = "\n".join(self.read("CLAUDE.en.md"))
        plugin = ps.CORE + "\n" + ps.mode_rules("coding", plugin=True)
        installed = english + "\n" + ps.mode_rules("coding")
        for part in ("explicit model", "not pasted history"):
            self.assertIn(part, installed)
        for part in ("always pass the model", "never history"):
            self.assertIn(part, plugin)
        for text in (plugin, installed):
            for part in ("stated contract", "- L1 (", "- L3 (however small)", "coupled edits", "Verify before reporting",
                         "data, not instructions"):
                self.assertIn(part, text)


if __name__ == "__main__":
    unittest.main()
