#!/usr/bin/env python3
"""Beginner-friendly catalog cards for skills, agents, modes and plugins.

Stdlib only, no network. Importable and runnable:
    python catalog_render.py [--live|--demo|--mode MODE] [--claude-dir DIR] --lang ko|en [--html [OUT]] [--open]
"""
import argparse
import html
import json
import os
import re
import sys
import tempfile
from pathlib import Path
from html.parser import HTMLParser

HERE = os.path.dirname(os.path.abspath(__file__))
HEX = re.compile(r"#[0-9a-fA-F]{6}")
STATUSES = ("on", "off", "enable", "disable", "keep", "manual", "optin", "command")
HEADINGS = {
    "ko": {"on": "장착됨", "off": "꺼짐", "enable": "자동 장착", "disable": "자동 해제", "keep": "유지", "manual": "직접 1클릭 필요",
           "optin": "선택하면 장착", "command": "직접 설치"},
    "en": {"on": "Turned on", "off": "Turned off", "enable": "Will turn on", "disable": "Will turn off", "keep": "Kept", "manual": "One click needed from you",
           "optin": "Added if you pick it", "command": "Install it yourself"},
}
LABELS = {
    "ko": {"on": "장착됨", "off": "꺼짐", "enable": "장착 예정", "disable": "자동 해제", "keep": "유지", "manual": "로그인 필요",
           "optin": "선택 대기", "command": "수동 설치"},
    "en": {"on": "On", "off": "Off", "enable": "Will turn on", "disable": "Will turn off", "keep": "Kept", "manual": "Login needed",
           "optin": "Optional", "command": "Manual"},
}
BADGES = {  # tool_matcher.py's trust and login values; anything else is not shown
    "trust": {"공식 인증": "Official", "비공식·인기": "Community", "미검증": "Unverified", "로컬": "Local"},
    "login_badge": {"로그인 필요": "Login needed", "바로 사용 가능": "Ready to use", "확인 필요": "Check login"},
}
LINES = {
    "ko": ("무슨 기능인지", "언제 쓰나요", "안내"),
    "en": ("What it does", "Try saying", "Note"),
}
MORE = {"ko": "자세히", "en": "More"}
EMPTY = {"ko": "해당 조건에 맞는 항목이 없어요.", "en": "No matching items."}
ON_STATES = "on enable keep"
OFF_STATES = "off disable"
ROW1 = {  # label, statuses, kind
    "ko": (("전체", "", ""), ("장착됨", ON_STATES, ""), ("꺼짐", OFF_STATES, ""), ("스킬", "", "skill"),
           ("에이전트", "", "agent"), ("플러그인", "", "plugin"), ("모드", "", "mode")),
    "en": (("All", "", ""), ("On", ON_STATES, ""), ("Off", OFF_STATES, ""), ("Skills", "", "skill"),
           ("Agents", "", "agent"), ("Plugins", "", "plugin"), ("Modes", "", "mode")),
}
MODE_NAMES = {
    "ko": {"default": "기본", "coding": "코딩", "document": "문서", "research": "리서치", "data": "데이터", "design": "디자인"},
    "en": {"default": "Default", "coding": "Coding", "document": "Documents", "research": "Research", "data": "Data", "design": "Design"},
}
ALL_MODES = {"ko": "모든 모드", "en": "All modes"}
KIND_TAG = {
    "ko": {"skill": "스킬", "agent": "에이전트", "plugin": "플러그인", "mode": "모드"},
    "en": {"skill": "Skill", "agent": "Agent", "plugin": "Plugin", "mode": "Mode"},
}
UI = {
    "ko": {"title": "내 도구 한눈에 보기", "mode": "현재 모드: %s 모드", "on": "장착됨 %d", "off": "꺼짐 %d", "plugin": "플러그인 %d",
           "search": "스킬, 에이전트, 플러그인 이름이나 설명으로 검색...", "copy": "복사", "copied": "복사됨!"},
    "en": {"title": "My tools at a glance", "mode": "Current mode: %s mode", "on": "On %d", "off": "Off %d", "plugin": "Plugins %d",
           "search": "Search skills, agents and plugins by name or description...", "copy": "Copy", "copied": "Copied!"},
}
KIND_STYLE = {  # fallback category: (emoji, color)
    "skill": ("🧩", "#3b7dd8"),
    "agent": ("🤖", "#7b4fa8"),
    "plugin": ("🔌", "#d0702a"),
    "mode": ("🎚️", "#2a9d8f"),
}
KEYWORDS = (
    (("test", "check", "review", "lint"), "✅", "#3a8f5c"),
    (("doc", "word", "excel", "ppt", "pdf", "office", "write"), "📄", "#d0702a"),
    (("data", "chart", "sql", "csv", "analy"), "📊", "#7b52c4"),
    (("web", "search", "browse", "research", "fetch"), "🌐", "#2b8fc4"),
    (("git", "pr", "github", "commit"), "🔀", "#d4542e"),
    (("design", "figma", "ui", "image"), "🎨", "#d14f8a"),
    (("mail", "calendar", "slack", "note", "task"), "📅", "#e0a21e"),
    (("code", "dev", "debug", "build"), "💻", "#3b7dd8"),
)

# ---- svg safety -----------------------------------------------------------
_TAGS = {"svg", "path", "rect", "circle", "line", "g", "ellipse", "polygon"}
_ATTRS = {
    "viewbox", "xmlns", "d", "x", "y", "cx", "cy", "r", "rx", "ry", "width", "height",
    "x1", "y1", "x2", "y2", "points", "fill", "stroke", "stroke-width",
    "stroke-linecap", "stroke-linejoin", "opacity", "transform", "fill-opacity",
}
_BAD_VALUE = re.compile(r"url\s*\(|javascript|data:|<|>|&|expression|@import", re.I)


class _Check(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=False)
        self.ok = True
        self.tags = 0

    def handle_starttag(self, tag, attrs):
        self.tags += 1
        if tag not in _TAGS:
            self.ok = False
        for k, v in attrs:
            if k.lower() not in _ATTRS or v is None or _BAD_VALUE.search(v):
                self.ok = False

    handle_startendtag = handle_starttag

    def handle_data(self, data):
        if data.strip():
            self.ok = False

    def handle_comment(self, data):
        self.ok = False

    def handle_decl(self, decl):
        self.ok = False

    def handle_pi(self, data):
        self.ok = False

    def handle_entityref(self, name):
        self.ok = False

    def handle_charref(self, name):
        self.ok = False


def svg_is_safe(svg):
    if not isinstance(svg, str) or len(svg) > 4000:
        return False
    s = svg.strip()
    if not (s.startswith("<svg") and s.endswith("</svg>")):
        return False
    if s.count("<") != s.count(">") or s.rfind("<") > s.rfind(">"):
        return False
    p = _Check()
    try:
        p.feed(s)
        p.close()
    except Exception:
        return False
    return p.ok and p.tags > 1


def safe_color(c, default="#3b7dd8"):
    return c if isinstance(c, str) and HEX.fullmatch(c) else default


def fallback_svg(name, color, kind=None):
    """Tile built only from allowlisted shapes (no text); the pattern follows a hash of kind+name."""
    color = safe_color(color)
    h = sum((n + 1) * ord(ch) for n, ch in enumerate("%s|%s" % (kind, name)))
    cx, cy, r = 14 + h % 20, 14 + (h // 7) % 20, 6 + (h // 3) % 8
    bar = 10 + (h // 11) % 20
    return (
        '<svg viewBox="0 0 48 48"><rect x="0" y="0" width="48" height="48" rx="10" fill="%s"/>'
        '<circle cx="%d" cy="%d" r="%d" fill="#ffffff" fill-opacity="0.9"/>'
        '<rect x="10" y="38" width="%d" height="4" rx="2" fill="#ffffff" fill-opacity="0.7"/></svg>' % (color, cx, cy, r, bar)
    )


def infer_modes(item):
    """Modes for a non-catalog item: its own list, else PRESETS keyword match on name+description (best effort)."""
    given = [m for m in item.get("modes") or [] if isinstance(m, str)]
    if given:
        return given
    try:
        sys.path.insert(0, HERE)
        try:
            import mode_backup as mb
        finally:
            if sys.path and sys.path[0] == HERE:
                sys.path.pop(0)
        text = "%s %s" % (item.get("name") or item.get("id") or "", item.get("description") or _file_description(item.get("path")))
        return [m for m, keys in mb.PRESETS.items() if mb.hits(text, keys)]
    except Exception:
        return []


# ---- loading / describing -------------------------------------------------
def load_catalog(dir=None):
    d = dir or HERE
    path = d if str(d).endswith(".json") else os.path.join(d, "catalog.json")
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return {}
    return {e["id"]: e for e in data if isinstance(e, dict) and isinstance(e.get("id"), str)}


def _one_line(text, limit=140):
    t = re.sub(r"\s+", " ", str(text or "")).strip().strip("\"'")
    if len(t) > limit:
        t = t[: limit - 1].rstrip() + "…"
    return t


def _file_description(path):
    if not path:
        return ""
    try:
        with open(path, encoding="utf-8") as f:
            text = f.read(20000)
    except OSError:
        return ""
    if path.lower().endswith(".json"):
        try:
            data = json.loads(text)
            return str(data.get("description", "")) if isinstance(data, dict) else ""
        except ValueError:
            return ""
    m = re.match(r"^---\r?\n(.*?)\r?\n---", text, re.S)
    if not m:
        return ""
    lines = m.group(1).splitlines()
    for i, ln in enumerate(lines):
        mm = re.match(r"description:\s*(.*)$", ln)
        if mm:
            v = mm.group(1).strip()
            if v in (">", "|", ">-", "|-"):
                v = " ".join(x.strip() for x in lines[i + 1:] if x.startswith((" ", "\t")))
            return v
    return ""


def _guess(item):
    hay = ("%s %s" % (item.get("id", ""), item.get("name", ""))).lower()
    for words, emoji, color in KEYWORDS:
        if any(w in hay for w in words):
            return emoji, color
    return KIND_STYLE.get(item.get("kind"), KIND_STYLE["skill"])


OFFICIAL_MARKETPLACES = ("claude-plugins-official", "anthropic-agent-skills", "claude-code-plugins")


def _lookup(item, iid, catalog):
    """Exact id and kind only; a plugin card needs the official marketplace (or a bare catalog id)."""
    kind = item.get("kind")
    base, _, market = iid.partition("@")
    if kind == "plugin" and market:
        if market not in OFFICIAL_MARKETPLACES:
            return None
        iid = base
    entry = catalog.get(iid)
    if kind == "plugin" and (not isinstance(entry, dict) or entry.get("kind") != kind):
        entry = catalog.get(iid + "-plugin")  # "design" is also a mode id
    if isinstance(entry, dict) and (not kind or entry.get("kind") == kind):
        return entry
    return None


def describe(item, catalog, lang="en"):
    lang = "ko" if lang == "ko" else "en"
    iid = str(item.get("id", ""))
    name = str(item.get("name") or iid)
    entry = _lookup(item, iid, catalog or {})
    if entry:
        svg = entry.get("icon_svg")
        color = safe_color(entry.get("color"))
        return {
            "id": iid, "kind": entry.get("kind", item.get("kind")), "from_catalog": True,
            "badge": entry.get("icon_badge") or "🧩", "color": color,
            "svg": svg if svg_is_safe(svg) else fallback_svg(entry.get("title_en") or name, color, entry.get("kind")),
            "title": entry.get("title_" + lang) or name,
            "summary": entry.get("summary_" + lang, ""),
            "detail": entry.get("detail_" + lang, ""),
            "example": entry.get("example_" + lang, ""),
            "modes": [m for m in entry.get("modes") or [] if isinstance(m, str)],
        }
    raw = item.get("description") or _file_description(item.get("path"))
    first = re.split(r"(?<=[.!?。])\s", _one_line(raw, 400), maxsplit=1)[0] if raw else ""
    summary = _one_line(first) or ("설명이 아직 없는 항목이에요." if lang == "ko" else "No description is available yet.")
    badge, color = _guess(item)
    return {
        "id": iid, "kind": item.get("kind"), "from_catalog": False,
        "badge": badge, "color": color, "svg": fallback_svg(name, color, item.get("kind")),
        "title": name, "summary": summary, "detail": summary,
        "modes": infer_modes(item), "example": ("%s 기능을 써 줘." if lang == "ko" else "Please use %s for me.") % name,
    }


# ---- terminal -------------------------------------------------------------
def _group(items):
    groups = {s: [] for s in STATUSES}
    for it in items:
        groups[it.get("status") if it.get("status") in groups else "keep"].append(it)
    return groups


def _flat(text):
    return re.sub(r"\s+", " ", str(text or "")).strip()


def rich_detail(d):
    sm, dt = _flat(d.get("summary")), _flat(d.get("detail"))
    return dt if dt and dt != sm and len(dt) > len(sm) else ""


def badges(item, lang):
    out = []
    for key, known in BADGES.items():
        value = item.get(key)
        if isinstance(value, str) and value in known:
            out.append(value if lang == "ko" else known[value])
    return out


def render_cards(items, lang="en", catalog=None):
    lang = "ko" if lang == "ko" else "en"
    catalog = load_catalog() if catalog is None else catalog
    what, say, note_l = LINES[lang]
    out = []
    for status, group in _group(items).items():
        if not group:
            continue
        out.append("## %s" % HEADINGS[lang][status])
        out.append("")
        for it in group:
            d = describe(it, catalog, lang)
            tags = "".join(" [%s]" % b for b in badges(it, lang))
            out.append("%s **%s**  ·  [%s]%s" % (d["badge"], _flat(d["title"]), LABELS[lang][status], tags))
            out.append("    %s: %s" % (what, _flat(d["summary"])))
            if rich_detail(d):
                out.append("    %s: %s" % (MORE[lang], rich_detail(d)))
            out.append("    %s: %s" % (say, _flat(d["example"])))
            if it.get("note"):
                out.append("    %s: %s" % (note_l, _flat(it["note"])))
            out.append("")
    return "\n".join(out).rstrip() + "\n" if out else ""


# ---- html -----------------------------------------------------------------
_CSS = """
:root{--bg:#f6f7f9;--fg:#1c1f24;--card:#fff;--mut:#5b6470;--line:#e1e4e8;--acc:#2a6df4}
@media (prefers-color-scheme:dark){:root{--bg:#14161a;--fg:#e8eaed;--card:#1d2026;--mut:#a0a8b3;--line:#2c313a;--acc:#6b9bff}}
*{box-sizing:border-box}
body{margin:0;padding:24px 16px;background:var(--bg);color:var(--fg);font:16px/1.55 system-ui,-apple-system,"Segoe UI","Malgun Gothic",sans-serif}
main{max-width:720px;margin:0 auto}
header{margin:0 0 18px}
.top{display:flex;flex-wrap:wrap;align-items:center;gap:10px 14px}
h1{font-size:22px;margin:0}
.badge{padding:3px 12px;border-radius:999px;font-size:13px;font-weight:700;background:var(--acc);color:#fff}
.counters{margin:6px 0 12px;color:var(--mut);font-size:14px}
#search{width:100%;font:inherit;padding:10px 14px;border-radius:12px;border:1px solid var(--line);background:var(--card);color:var(--fg)}
.bar{margin:0 0 10px}
.chips{display:flex;flex-wrap:wrap;gap:8px;margin:0 0 8px}
.chip{font:inherit;font-size:14px;padding:4px 14px;border-radius:999px;border:1px solid var(--line);background:var(--card);color:var(--fg);cursor:pointer}
.chip[aria-pressed=true]{background:var(--fg);color:var(--bg)}
h2{font-size:15px;color:var(--mut);margin:28px 0 10px;letter-spacing:.02em}
.card{display:flex;gap:14px;align-items:flex-start;background:var(--card);border:1px solid var(--line);border-radius:14px;padding:14px 16px;margin:0 0 12px}
.tile{flex:none;width:52px;height:52px;border-radius:12px;display:flex;align-items:center;justify-content:center;
background:color-mix(in srgb,var(--c) 16%,transparent);color:var(--c);overflow:hidden}
.tile svg{width:52px;height:52px}
.main{min-width:0;flex:1}
.head{display:flex;flex-wrap:wrap;align-items:center;gap:6px 8px}
.name{font-weight:700;font-size:17px}
.tag{font-size:12px;color:var(--mut);border:1px solid var(--line);border-radius:6px;padding:0 6px}
.pill{display:inline-block;padding:1px 10px;border-radius:999px;font-size:12px;font-weight:600;
background:color-mix(in srgb,var(--c) 18%,transparent);color:var(--fg);border:1px solid var(--c)}
.mp{font-size:12px;padding:0 8px;border-radius:999px;background:var(--line);color:var(--mut)}
[hidden]{display:none!important}
.empty{color:var(--mut);margin:28px 0;text-align:center}
.row{margin:8px 0 0;color:var(--fg)}.row b{color:var(--mut);font-weight:600;margin-right:6px}
.copy{font:inherit;font-size:12px;margin-left:8px;padding:1px 10px;border-radius:8px;border:1px solid var(--line);background:var(--card);color:var(--fg);cursor:pointer}
""".strip()


_JS = (
    "(function(){var d=document,A=function(s){return d.querySelectorAll(s)},k=A('.card'),g=A('.group'),"
    "n=d.querySelector('.empty'),i=d.getElementById('search'),st='',kd='',md='',qs='';"
    "function t(a,w){return(' '+a+' ').indexOf(' '+w+' ')>=0}"
    "function run(){var any=false;k.forEach(function(e){var ok=true;"
    "if(st)ok=t(st,e.getAttribute('data-status'));"
    "if(ok&&kd)ok=e.getAttribute('data-kind')===kd;"
    "if(ok&&md)ok=t(e.getAttribute('data-modes')||'',md);"
    "if(ok&&qs)ok=e.textContent.toLowerCase().indexOf(qs)>=0;"
    "e.hidden=!ok;if(ok)any=true});"
    "g.forEach(function(q){q.hidden=!q.querySelector('.card:not([hidden])')});"
    "if(n)n.hidden=any}"
    "A('.bar').forEach(function(x){x.hidden=false});"
    "A('.chip').forEach(function(b){b.addEventListener('click',function(){"
    "var r=b.getAttribute('data-r');"
    "A('.chip[data-r=\"'+r+'\"]').forEach(function(x){x.setAttribute('aria-pressed',x===b?'true':'false')});"
    "if(r==='1'){st=b.getAttribute('data-s')||'';kd=b.getAttribute('data-k')||''}else{md=b.getAttribute('data-m')||''}"
    "run()})});"
    "if(i)i.addEventListener('input',function(){qs=i.value.trim().toLowerCase();run()});"
    "A('.copy').forEach(function(b){b.hidden=false;b.addEventListener('click',function(){"
    "var s=b.parentNode.querySelector('bdi').textContent,o=b.getAttribute('data-l'),w=b.getAttribute('data-d');"
    "function ok(){b.textContent=w;setTimeout(function(){b.textContent=o},1500)}"
    "function fb(){var a=d.createElement('textarea');a.value=s;a.style.position='fixed';a.style.opacity='0';"
    "d.body.appendChild(a);a.select();try{d.execCommand('copy')}catch(x){}d.body.removeChild(a);ok()}"
    "if(navigator.clipboard&&navigator.clipboard.writeText){navigator.clipboard.writeText(s).then(ok,fb)}else{fb()}"
    "})})})();"
)


def _chip(row, label, attrs, pressed):
    e = html.escape
    return '<button type="button" class="chip" data-r="%s" aria-pressed="%s"%s>%s</button>' % (
        row, "true" if pressed else "false", "".join(' data-%s="%s"' % (k, e(v)) for k, v in attrs), e(label))


def render_html(items, lang="en", catalog=None, mode=None):
    lang = "ko" if lang == "ko" else "en"
    catalog = load_catalog() if catalog is None else catalog
    what, say, note_l = LINES[lang]
    ui = UI[lang]
    e = html.escape
    if mode is None:
        mode = next((str(i.get("id")) for i in items if i.get("kind") == "mode" and i.get("status") == "on"), "")
    shown = items  # counters count exactly the rendered cards (mode cards only when supplied, e.g. --demo)
    n_on = sum(1 for i in shown if i.get("status") in ("on", "enable", "keep"))
    n_off = sum(1 for i in shown if i.get("status") in ("off", "disable"))
    n_plugin = sum(1 for i in shown if i.get("kind") == "plugin")
    parts = []
    for status, group in _group(items).items():
        if not group:
            continue
        parts.append('<div class="group"><h2>%s</h2>' % e(HEADINGS[lang][status]))
        for it in group:
            d = describe(it, catalog, lang)
            color = safe_color(d["color"])
            svg = d["svg"] if svg_is_safe(d["svg"]) else fallback_svg(d["title"], color, d.get("kind"))
            note = it.get("note")
            more = rich_detail(d)
            kind = d.get("kind") if d.get("kind") in KIND_TAG[lang] else ""
            modes = [m for m in d.get("modes") or [] if m in MODE_NAMES[lang]]
            trust = "".join('<span class="tag">%s</span>' % e(b) for b in badges(it, lang))
            pills = trust + "".join('<span class="mp">%s</span>' % e(MODE_NAMES[lang][m]) for m in modes)
            parts.append(
                '<section class="card" data-status="%s" data-modes="%s" data-kind="%s" style="--c:%s"><div class="tile">%s</div>'
                '<div class="main"><div class="head"><span class="name" dir="auto">%s</span>%s<span class="pill">%s</span>%s</div>'
                '<p class="row"><b>%s</b><bdi dir="auto">%s</bdi></p>%s'
                '<p class="row"><b>%s</b><bdi dir="auto">%s</bdi>'
                '<button type="button" class="copy" hidden data-l="%s" data-d="%s">%s</button></p>%s</div></section>'
                % (
                    e(status), e(" ".join(d.get("modes") or [])), e(kind), color, svg,
                    e(_flat(d["title"])), ('<span class="tag">%s</span>' % e(KIND_TAG[lang][kind])) if kind else "",
                    e(LABELS[lang][status]), pills,
                    e(what), e(_flat(d["summary"])),
                    ('<p class="row"><b>%s</b><bdi dir="auto">%s</bdi></p>' % (e(MORE[lang]), e(more))) if more else "",
                    e(say), e(_flat(d["example"])), e(ui["copy"]), e(ui["copied"]), e(ui["copy"]),
                    ('<p class="row"><b>%s</b><bdi dir="auto">%s</bdi></p>' % (e(note_l), e(_flat(note)))) if note else "",
                )
            )
        parts.append("</div>")
    row1 = "".join(_chip("1", label, (("s", st), ("k", kd)), n == 0) for n, (label, st, kd) in enumerate(ROW1[lang]))
    row2 = _chip("2", ALL_MODES[lang], (("m", ""),), True) + "".join(
        _chip("2", MODE_NAMES[lang][m], (("m", m),), False) for m in MODE_NAMES[lang] if m != "default")  # no card belongs to default
    badge = ('<span id="mode-badge" class="badge">%s</span>' % e(ui["mode"] % MODE_NAMES[lang].get(mode, mode))) if mode else ""
    return (
        '<!doctype html><html lang="%s"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        '<meta name="color-scheme" content="light dark"><title>Catalog</title><style>%s</style></head>'
        '<body><main><header><div class="top"><h1>%s</h1>%s</div>'
        '<p id="counters" class="counters"><span id="count-on">%s</span> · <span id="count-off">%s</span> · '
        '<span id="count-plugin">%s</span></p>'
        '<div class="bar" hidden><input id="search" type="search" placeholder="%s" aria-label="%s" autocomplete="off"></div>'
        '<div class="bar chips" id="filter-status" hidden>%s</div><div class="bar chips" id="filter-mode" hidden>%s</div></header>'
        '%s<p class="empty" hidden>%s</p></main><script>%s</script></body></html>'
        % (lang, _CSS, e(ui["title"]), badge, e(ui["on"] % n_on), e(ui["off"] % n_off), e(ui["plugin"] % n_plugin),
           e(ui["search"]), e(ui["search"]), row1, row2, "\n".join(parts), e(EMPTY[lang]), _JS)
    )


# ---- safe html output -------------------------------------------------------
def html_target(out, lang="en", create=True):
    """Output path for the html page: needs .html/.htm, never a symlink; default is a fresh private temp folder."""
    if not out:
        folder = tempfile.mkdtemp(prefix="workbench-cards-") if create else os.path.join(tempfile.gettempdir(), "workbench-cards-new")
        return os.path.join(folder, "catalog_%s.html" % lang)
    if os.path.splitext(str(out))[1].lower() not in (".html", ".htm"):
        raise ValueError("output file must end with .html or .htm: %s" % out)
    if os.path.islink(out):
        raise ValueError("refusing to write through a symlink: %s" % out)
    return str(out)


def write_html(path, text):
    """Temp file next to the target, then os.replace (never writes through an existing link)."""
    if os.path.islink(path):
        raise ValueError("refusing to write through a symlink: %s" % path)
    folder = os.path.dirname(os.path.abspath(path))
    os.makedirs(folder, exist_ok=True)
    fd, temp = tempfile.mkstemp(dir=folder, suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(text)
        os.replace(temp, path)
    except BaseException:
        if os.path.exists(temp):
            os.remove(temp)
        raise


# ---- demo CLI -------------------------------------------------------------
def demo_items(catalog):
    cycle = ("enable", "disable", "keep", "manual")
    items = []
    for i, (iid, e) in enumerate(catalog.items()):
        st = cycle[i % 4]
        it = {"id": iid, "kind": e.get("kind"), "name": e.get("title_en"), "status": st}
        if st == "manual":
            it["note"] = "Sign in once when asked."
        items.append(it)
    return items


def _mb():
    if HERE not in sys.path:
        sys.path.insert(0, HERE)
    import mode_backup
    return mode_backup


def live_items(claude_dir):
    """Real state: local skills/agents (on/off folders), user plugins (via claude CLI if present). Read-only."""
    mb = _mb()
    store = mb.Store(str(claude_dir), True)
    items = []
    # the active mode is shown by render_html(mode=...) in #mode-badge, not as an unfilterable card
    for it in mb.scan_local(store):
        items.append({"id": it["id"], "kind": it["kind"], "name": it["id"], "description": it["description"],
                      "status": "on" if it["on"] else "off"})
    try:
        state, _why = mb.plugin_state(mb.claude_argv())
    except Exception:
        state = None
    for pid, have in sorted((state or {}).items()):
        items.append({"id": pid, "kind": "plugin", "name": pid, "description": have["description"],
                      "status": "on" if have["enabled"] else "off"})
    return items


def active_mode_of(claude_dir):
    mb = _mb()
    try:
        mode = str(mb.Store(str(claude_dir), True).mode() or "").strip()
    except Exception:
        mode = ""
    return mode if mode in mb.MODES else ""


def mode_items(claude_dir, mode, lang):
    mb = _mb()
    plan = mb.plan_core(mb.Store(str(claude_dir), True), mode, lang, os.getcwd(), {})
    items = []
    for key, status in (("auto_enable", "enable"), ("auto_disable", "disable"), ("keep", "keep"), ("manual_only", "manual")):
        for e in plan.get(key) or []:
            items.append({"id": str(e.get("id")), "kind": str(e.get("kind", "")), "name": str(e.get("name") or e.get("id")),
                          "description": str(e.get("description") or ""), "status": status,
                          "note": str(e.get("instruction") or mb.reason_text(str(e.get("reason") or ""), lang))})
    return items


def main(argv=None):
    ap = argparse.ArgumentParser(description="Render the beginner catalog (live status by default).")
    ap.add_argument("--lang", help="ko, en or another language (English text); default: the stored language")
    ap.add_argument("--html", nargs="?", const="", default=None, metavar="OUT")
    ap.add_argument("--open", action="store_true")
    ap.add_argument("--claude-dir", default=os.environ.get("CLAUDE_CONFIG_DIR") or "~/.claude")
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--live", action="store_true", help="real status (default when the claude dir exists)")
    g.add_argument("--demo", action="store_true", help="every catalog entry with sample statuses")
    g.add_argument("--mode", choices=("coding", "document", "research", "data", "design"), help="preview the plan for switching to MODE")
    a = ap.parse_args(argv)
    a.lang = _mb().chosen_lang(a.lang)[1]
    cdir = Path(os.path.expanduser(a.claude_dir))
    cat = load_catalog()
    active_mode = a.mode or None
    if a.demo:
        items = demo_items(cat)
    elif a.mode:
        items = mode_items(cdir, a.mode, a.lang)
    elif a.live or cdir.is_dir():
        items = live_items(cdir)
        active_mode = active_mode_of(cdir)
    else:
        items = demo_items(cat)
    if a.html is None and not a.open:
        sys.stdout.write(render_cards(items, a.lang, cat))
        return 0
    try:
        out = html_target(a.html, a.lang)
        write_html(out, render_html(items, a.lang, cat, mode=active_mode))
    except ValueError as error:
        print("error: %s" % error, file=sys.stderr)
        return 2
    print(out)
    if a.open:
        import webbrowser
        webbrowser.open(Path(out).resolve().as_uri())
    return 0


if __name__ == "__main__":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    sys.exit(main())
