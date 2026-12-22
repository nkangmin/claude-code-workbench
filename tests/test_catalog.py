import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
SK = ROOT / "templates" / "basic" / ".claude" / "skills"
AG = ROOT / "templates" / "basic" / ".claude" / "agents"
MODES = ("coding", "document", "research", "data", "design")
sys.path.insert(0, str(SK / "mode-default"))
import catalog_render as cr  # noqa: E402

CAT = cr.load_catalog()
FIELDS = ("title", "summary", "detail", "example")


class CatalogEntries(unittest.TestCase):
    def ids(self):
        skills = [p.name for p in SK.iterdir() if (p / "SKILL.md").exists()]
        agents = [p.stem for p in AG.glob("*.md")]
        return skills + agents + list(MODES)

    def test_every_item_has_entry(self):
        self.assertGreater(len(self.ids()), 20)
        for i in self.ids():
            self.assertIn(i, CAT, i)
            e = CAT[i]
            for lang in ("ko", "en"):
                for f in FIELDS:
                    v = e.get("%s_%s" % (f, lang))
                    self.assertTrue(isinstance(v, str) and len(v.strip()) > 3, (i, f, lang))
            self.assertTrue(re.search("[가-힣]", e["summary_ko"]), i)
            self.assertTrue(cr.svg_is_safe(e["icon_svg"]), i)
            self.assertLess(len(e["icon_svg"].encode()), 600, i)
            self.assertRegex(e["color"], r"^#[0-9a-fA-F]{6}$")
            self.assertIsInstance(e["modes"], list)
            self.assertTrue(e["icon_badge"])

    def test_modes_and_plugins(self):
        kinds = [e["kind"] for e in CAT.values()]
        self.assertEqual(sum(k == "mode" for k in kinds), 5)
        self.assertGreaterEqual(sum(k == "plugin" for k in kinds), 8)
        svgs = [e["icon_svg"] for e in CAT.values()]
        self.assertEqual(len(svgs), len(set(svgs)))


class Safety(unittest.TestCase):
    def test_svg_allowlist(self):
        bad = [
            '<svg viewBox="0 0 48 48"><script>alert(1)</script></svg>',
            '<svg viewBox="0 0 48 48" onload="x()"><path d="M0 0"/></svg>',
            '<svg viewBox="0 0 48 48"><path d="M0 0" style="fill:url(http://x)"/></svg>',
            '<svg viewBox="0 0 48 48"><a href="javascript:1"><path d="M0 0"/></a></svg>',
            '<svg viewBox="0 0 48 48"><path d="M0 0" fill="url(#a)"/></svg>',
            "<div>x</div>",
        ]
        for b in bad:
            self.assertFalse(cr.svg_is_safe(b), b)

    def test_svg_unterminated_tag(self):
        bad = [
            '<svg><rect/><img src=x onerror=alert(1) x="</svg>',
            '<svg viewBox="0 0 1 1"><rect/><rect x="a<b"/></svg>',
            '<svg viewBox="0 0 1 1"><rect/></svg><',
        ]
        for b in bad:
            self.assertFalse(cr.svg_is_safe(b), b)
        self.assertTrue(cr.svg_is_safe('<svg viewBox="0 0 48 48"><path d="M0 0"/></svg>'))

    def test_xss_html(self):
        cat = {"evil": {"id": "evil", "kind": "skill", "icon_badge": "<b>", "color": "red;}</style><script>",
                        "icon_svg": '<svg viewBox="0 0 48 48"><script>alert(2)</script></svg>',
                        "title_ko": "<img src=x onerror=alert(3)>", "title_en": "<img src=x onerror=alert(3)>",
                        "summary_ko": '"quoted" <i>', "summary_en": '"quoted" <i>',
                        "example_ko": "<u>", "example_en": "<u>"}}
        items = [
            {"id": "<script>alert(1)</script>", "kind": "skill", "name": "<script>alert(1)</script>",
             "description": 'He said "hi" & <b>bold</b> onerror="x"', "status": "enable", "note": "<script>n</script>"},
            {"id": "evil", "kind": "skill", "name": "evil", "status": "keep"},
        ]
        out = cr.render_html(items, "en", cat)
        self.assertEqual(out.count("<script"), 1)
        self.assertNotIn("alert(1)</script>", out)
        self.assertNotIn("<img", out)
        self.assertNotIn("<i>", out)
        self.assertNotIn("alert(2)", out)
        self.assertIn("&lt;script&gt;alert(1)&lt;/script&gt;", out)
        self.assertIn("&quot;hi&quot;", out)
        self.assertNotIn("http://", out)

    def test_zero_network_and_adaptive(self):
        out = cr.render_html([{"id": "check", "kind": "skill", "name": "check", "status": "keep"}], "ko", CAT)
        self.assertIn("prefers-color-scheme:dark", out)
        self.assertNotRegex(out, r"(src|href)=")


class Terminal(unittest.TestCase):
    ITEMS = [
        {"id": "check", "kind": "skill", "name": "check", "status": "enable"},
        {"id": "fix", "kind": "skill", "name": "fix", "status": "disable"},
        {"id": "idea", "kind": "skill", "name": "idea", "status": "keep"},
        {"id": "git-pr", "kind": "plugin", "name": "git-pr", "status": "manual", "note": "Sign in."},
    ]

    def test_ko_format(self):
        out = cr.render_cards(self.ITEMS, "ko", CAT)
        self.assertNotIn("|", out)
        heads = [out.index(h) for h in ("자동 장착", "자동 해제", "유지", "직접 1클릭 필요")]
        self.assertEqual(heads, sorted(heads))
        self.assertIn("🔍 **저장 전 점검**  ·  [장착 예정]\n    무슨 기능인지: ", out)
        self.assertIn("[자동 해제]", out)
        self.assertIn("[로그인 필요]", out)
        self.assertRegex(out, r"\n    언제 쓰나요: .+\n")
        self.assertIn("\n\n", out)

    def test_en_format(self):
        out = cr.render_cards(self.ITEMS, "en", CAT)
        for s in ("Will turn on", "Will turn off", "Kept", "One click needed from you", "What it does:", "Try saying:"):
            self.assertIn(s, out)
        self.assertNotRegex(out, "[가-힣]")

    def test_fallback_from_skill_md(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "SKILL.md"
            p.write_text("---\nname: zzz\ndescription: Makes tidy charts from CSV files. Extra.\n---\nbody", encoding="utf-8")
            desc = cr.describe({"id": "zzz-unknown", "kind": "skill", "name": "zzz", "path": str(p)}, CAT, "en")
            self.assertFalse(desc["from_catalog"])
            self.assertEqual(desc["summary"], "Makes tidy charts from CSV files.")
            self.assertTrue(cr.svg_is_safe(desc["svg"]) or desc["svg"].startswith("<svg"))
            self.assertRegex(desc["color"], r"^#[0-9a-fA-F]{6}$")

    def test_open_not_default(self):
        with mock.patch("webbrowser.open") as op:
            with tempfile.TemporaryDirectory() as d:
                out = os.path.join(d, "o.html")
                import io, contextlib
                with contextlib.redirect_stdout(io.StringIO()):
                    cr.main(["--demo", "--lang", "en", "--html", out])
                self.assertTrue(os.path.exists(out))
            op.assert_not_called()

    def test_html_output_guards(self):
        with tempfile.TemporaryDirectory() as d:
            for bad in (os.path.join(d, "o.txt"), os.path.join(d, "o")):
                with self.assertRaises(ValueError):
                    cr.html_target(bad, "en")
            target = os.path.join(d, "t.html")
            open(target, "w").write("keep")
            link = os.path.join(d, "l.html")
            try:
                os.symlink(target, link)
            except (OSError, NotImplementedError):
                link = None
            if link:
                with self.assertRaises(ValueError):
                    cr.write_html(link, "x")
                self.assertEqual(open(target).read(), "keep")
            cr.write_html(os.path.join(d, "sub", "ok.html"), "<p>é</p>")
            self.assertEqual([n for n in os.listdir(os.path.join(d, "sub"))], ["ok.html"])
        first, second = cr.html_target("", "en"), cr.html_target("", "en")
        self.addCleanup(lambda: [os.rmdir(os.path.dirname(p)) for p in (first, second)])
        self.assertNotEqual(first, second)

    def test_hex_rejects_trailing_newline(self):
        self.assertEqual(cr.safe_color("#aabbcc\n"), "#3b7dd8")
        self.assertEqual(cr.safe_color("#aabbcc"), "#aabbcc")

    def test_cli_runs(self):
        r = subprocess.run([sys.executable, str(ROOT / "tools" / "catalog_view.py"), "--demo", "--lang", "en"],
                           capture_output=True, text=True, encoding="utf-8", env={**os.environ, "PYTHONUTF8": "1"})
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("Will turn on", r.stdout)


def _all_text():
    return (SK / "mode-default" / "catalog.json").read_text(encoding="utf-8") + \
        (SK / "mode-default" / "catalog_render.py").read_text(encoding="utf-8")


class Upgrade(unittest.TestCase):
    def test_no_mojibake(self):
        text = _all_text()
        self.assertNotIn("\ufffd", text)
        self.assertFalse([c for c in text if 0xD800 <= ord(c) < 0xE000])
        for e in CAT.values():
            self.assertNotIn("\ufffd", e["icon_badge"])

    def test_detail_and_example_rendered(self):
        e = CAT["check"]
        items = [{"id": "check", "kind": "skill", "name": "check", "status": "on"}]
        for fn in (cr.render_cards, cr.render_html):
            out = fn(items, "en", CAT)
            self.assertIn(e["detail_en"].split(".")[0][:30], out)
            self.assertIn(e["example_en"], out)
        same = {"x": {"id": "x", "kind": "skill", "title_en": "X", "summary_en": "Same text here.", "detail_en": "Same text here.",
                      "example_en": "Say x.", "icon_svg": "", "color": "#112233"}}
        self.assertNotIn("More:", cr.render_cards([{"id": "x", "kind": "skill", "status": "on"}], "en", same))

    def test_html_header_has_tile_and_no_emoji(self):
        out = cr.render_html([{"id": "check", "kind": "skill", "name": "check", "status": "on"}], "en", CAT)
        self.assertIn('<div class="tile"><svg', out)
        self.assertIn('<span class="name" dir="auto">Check before saving</span>', out)
        self.assertNotIn(CAT["check"]["icon_badge"], out)

    def test_fallback_svg_always_safe(self):
        names = ["", "x", "<script>", '"><svg onload=1>', "한글", "a" * 5000, "url(javascript:1)", "&amp;", "\n"]
        for kind in (None, "skill", "agent", "plugin", "mode", "<b>"):
            for n in names:
                for c in ("#112233", "red;}", None):
                    self.assertTrue(cr.svg_is_safe(cr.fallback_svg(n, c, kind)), (kind, n, c))
        self.assertFalse(cr.svg_is_safe('<svg viewBox="0 0 1 1"><text>a</text></svg>'))

    def test_html_filter_page(self):
        evil = '"><script>alert(9)</script>'
        items = [{"id": "check", "kind": "skill", "name": "check", "status": "on"},
                 {"id": evil, "kind": "plugin", "name": evil, "status": "off", "description": "d"}]
        for lang, labels in (("ko", ("전체", "장착됨", "꺼짐", "스킬", "에이전트", "플러그인", "모든 모드", "코딩", "문서", "리서치", "데이터")),
                             ("en", ("All", "On", "Off", "Skills", "Agents", "Plugins", "All modes", "Coding", "Documents", "Research", "Data"))):
            out = cr.render_html(items, lang, CAT)
            for w in labels:
                self.assertIn(">%s</button>" % w, out)  # filter chips
            self.assertNotRegex(out, r"https?://")
            for bad in ("innerHTML", "eval(", "document.write", "outerHTML"):
                self.assertNotIn(bad, out)
            self.assertEqual(out.count("<script"), 1)
            js = out.split("<script>")[1].split("</script>")[0]
            self.assertNotIn("alert(9)", js)
            self.assertNotIn("check", js)
            self.assertEqual(out.count('class="card"'), 2)
            self.assertIn('data-status="on" data-modes="coding"', out)
            self.assertNotIn(evil, out)
            self.assertNotRegex(out, r'class="card"[^>]*\shidden')  # all visible without js

    def test_group_wrapper_and_empty_state(self):
        items = [{"id": "check", "kind": "skill", "name": "check", "status": "on"},
                 {"id": "x", "kind": "skill", "name": "x", "status": "off", "description": "d"}]
        for lang, msg in (("ko", "해당 조건에 맞는 항목이 없어요."), ("en", "No matching items.")):
            out = cr.render_html(items, lang, CAT)
            self.assertEqual(out.count('<div class="group"><h2>'), 2)
            self.assertIn('<p class="empty" hidden>%s</p>' % msg, out)
            js = out.split("<script>")[1].split("</script>")[0]
            self.assertIn(".group", js)
            self.assertIn("q.hidden=", js)
            self.assertIn("n.hidden=any", js)
            self.assertNotRegex(out, r'class="group"[^>]*\shidden')

    def test_inferred_modes_for_custom_skill(self):
        it = {"id": "my-helper", "kind": "skill", "name": "my-helper", "status": "on", "description": "테스트와 디버그를 도와요."}
        self.assertIn("coding", cr.describe(it, {}, "ko")["modes"])
        self.assertIn('data-modes="coding"', cr.render_html([it], "ko", {}))
        none = {"id": "zz", "kind": "skill", "name": "zz", "status": "on", "description": "hello"}
        self.assertEqual(cr.describe(none, {}, "en")["modes"], [])
        self.assertEqual(cr.describe(dict(none, modes=["data"]), {}, "en")["modes"], ["data"])

    def test_html_header_search_counters_copy(self):
        items = [{"id": "coding", "kind": "mode", "name": "coding", "status": "on"},
                 {"id": "check", "kind": "skill", "name": "check", "status": "on"},
                 {"id": "x", "kind": "plugin", "name": "x", "status": "off", "description": "d"}]
        ko = cr.render_html(items, "ko", CAT)
        for s in ("현재 모드: 코딩 모드", "장착됨 2</span>", "꺼짐 1</span>", "플러그인 1</span>", 'id="search"', 'id="filter-status"',
                  'id="filter-mode"', "스킬, 에이전트, 플러그인 이름이나 설명으로 검색...", 'class="copy"', "복사됨!", "navigator.clipboard",
                  "textarea", "prefers-color-scheme:dark"):
            self.assertIn(s, ko)
        en = cr.render_html(items, "en", CAT)
        self.assertIn("Current mode: Coding mode", en)
        self.assertIn("Copied!", en)
        self.assertNotRegex(en, "[가-힣]")
        self.assertNotRegex(ko + en, r"(src|href)=")

    def test_html_xss_in_new_fields(self):
        evil = '<script>alert(1)</script>'
        out = cr.render_html([{"id": evil, "kind": evil, "name": evil, "status": "on", "description": evil, "modes": [evil]}],
                             "en", {}, mode=evil)
        self.assertEqual(out.count("<script"), 1)
        self.assertNotIn(evil, out)
        self.assertIn("&lt;script&gt;", out)


FAKE = (
    "import json,sys\n"
    "if sys.argv[1:4]==['plugin','list','--json']:\n"
    "    print(json.dumps([{'id':'git-pr@claude-plugins-official','scope':'user','enabled':True,'description':'PRs'},"
    "{'id':'old@claude-plugins-official','scope':'user','enabled':False}]))\n"
    "else:\n    sys.exit(1)\n"
)


class Live(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.cd = Path(self.tmp.name) / "claude"
        (self.cd / "skills" / "check").mkdir(parents=True)
        (self.cd / "skills" / "check" / "SKILL.md").write_text("---\ndescription: Checks things.\n---\n", encoding="utf-8")
        (self.cd / "skills-off" / "idea").mkdir(parents=True)
        (self.cd / "skills-off" / "idea" / "SKILL.md").write_text("---\ndescription: Ideas.\n---\n", encoding="utf-8")
        (self.cd / "agents").mkdir()
        (self.cd / "agents" / "reviewer.md").write_text("---\ndescription: Reviews.\n---\n", encoding="utf-8")
        (self.cd / "mode").write_text("coding", encoding="utf-8")
        fake = Path(self.tmp.name) / "fake_claude.py"
        fake.write_text(FAKE, encoding="utf-8")
        self.env = {**os.environ, "PYTHONUTF8": "1", "WORKBENCH_CLAUDE_BIN": json.dumps([sys.executable, str(fake)])}

    def run_view(self, *args, env=None):
        return subprocess.run([sys.executable, str(ROOT / "tools" / "catalog_view.py"), "--claude-dir", str(self.cd), *args],
                              capture_output=True, text=True, encoding="utf-8", env=env or self.env)

    def test_live_default_cards(self):
        before = sorted(str(p) for p in self.cd.rglob("*"))
        r = self.run_view("--lang", "en")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("## Turned on", r.stdout)
        self.assertIn("## Turned off", r.stdout)
        self.assertIn("[On]", r.stdout)
        self.assertIn("[Off]", r.stdout)
        self.assertIn("Git and PR plugin", r.stdout)
        self.assertIn("old@claude-plugins-official", r.stdout)
        self.assertIn("Check before saving", r.stdout)
        self.assertEqual(before, sorted(str(p) for p in self.cd.rglob("*")))

    def test_live_without_claude_cli(self):
        env = {**self.env, "WORKBENCH_CLAUDE_BIN": json.dumps([sys.executable, str(Path(self.tmp.name) / "nope.py")])}
        r = self.run_view("--lang", "en", env=env)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("Check before saving", r.stdout)
        self.assertNotIn("Git and PR plugin", r.stdout)

    def test_live_html_and_mode_preview(self):
        out = Path(self.tmp.name) / "o.html"
        r = self.run_view("--lang", "ko", "--live", "--html", str(out))
        self.assertEqual(r.returncode, 0, r.stderr)
        page = out.read_text(encoding="utf-8")
        self.assertIn('data-status="off"', page)
        self.assertIn('data-status="on"', page)
        r = self.run_view("--lang", "en", "--mode", "document")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("##", r.stdout)

    def test_demo_vs_live(self):
        demo = self.run_view("--demo", "--lang", "en").stdout
        live = self.run_view("--live", "--lang", "en").stdout
        self.assertIn("Will turn on", demo)
        self.assertNotIn("Will turn on", live)
        self.assertIn("Turned off", live)

    def test_wrapper_delegates(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location("cv", ROOT / "tools" / "catalog_view.py")
        cv = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cv)
        self.assertIs(cv.main, cr.main)

    def test_demo_lists_all(self):
        r = self.run_view("--demo", "--lang", "en")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("Check before saving", r.stdout)
        self.assertIn("Will turn on", r.stdout)



class AuditDescribe(unittest.TestCase):
    def test_describe_matches_id_kind_and_official_market(self):
        self.assertTrue(cr.describe({"id": "testing@claude-plugins-official", "kind": "plugin"}, CAT, "en")["from_catalog"])
        self.assertFalse(cr.describe({"id": "design@evil-market", "kind": "plugin"}, CAT, "en")["from_catalog"])
        self.assertFalse(cr.describe({"id": "testing", "kind": "skill"}, CAT, "en")["from_catalog"])
        self.assertFalse(cr.describe({"id": "debugger", "kind": "skill"}, CAT, "en")["from_catalog"])

    def test_html_spans_are_isolated_for_bidi(self):
        out = cr.render_html([{"id": "x\u202eevil", "kind": "skill", "status": "keep", "note": "n\u202e"}], "en", {})
        self.assertIn('dir="auto"', out)
        self.assertGreaterEqual(out.count("<bdi"), 2)


class ParityAndCounters(unittest.TestCase):
    def test_agent_modes_match_mode_backup_policy(self):
        import mode_backup as mb
        agents = [e for e in json.loads((SK / "mode-default" / "catalog.json").read_text(encoding="utf-8")) if e["kind"] == "agent"]
        self.assertGreaterEqual(len(agents), 8)
        for e in agents:
            for m in MODES:
                runtime = e["id"] in mb.PROTECTED_AGENTS or e["id"] in mb.AGENT_POLICY[m]["on"]
                self.assertEqual(m in e["modes"], runtime, (e["id"], m))

    def counters_match_cards(self, items, mode=None):
        page = cr.render_html(items, "en", CAT, mode=mode)
        nums = {k: int(re.search(r'id="count-%s">[^<]*?(\d+)<' % k, page).group(1)) for k in ("on", "off", "plugin")}
        cards = re.findall(r'<section class="card" data-status="(\w+)"[^>]*data-kind="(\w*)"', page)
        self.assertEqual(len(cards), len(items))
        self.assertEqual(nums["on"], sum(1 for s, _ in cards if s in ("on", "enable", "keep")))
        self.assertEqual(nums["off"], sum(1 for s, _ in cards if s in ("off", "disable")))
        self.assertEqual(nums["plugin"], sum(1 for _, k in cards if k == "plugin"))
        return page, cards

    def test_demo_counters_equal_cards_and_mode_filter_exists(self):
        page, cards = self.counters_match_cards(cr.demo_items(CAT))
        self.assertIn("mode", [k for _, k in cards])
        self.assertIn('data-k="mode"', page)

    def test_live_has_badge_and_no_mode_card(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "skills" / "demo").mkdir(parents=True)
            (root / "skills" / "demo" / "SKILL.md").write_text("---\nname: demo\ndescription: d\n---\n", encoding="utf-8")
            (root / "mode").write_text("data\n", encoding="utf-8")
            with mock.patch.object(cr._mb(), "plugin_state", return_value=({}, "")):
                items = cr.live_items(root)
            self.assertEqual(cr.active_mode_of(root), "data")
        self.assertFalse([i for i in items if i["kind"] == "mode"])
        page, cards = self.counters_match_cards(items, mode="data")
        self.assertIn('id="mode-badge"', page)
        self.assertNotIn("mode", [k for _, k in cards])


if __name__ == "__main__":
    unittest.main()
