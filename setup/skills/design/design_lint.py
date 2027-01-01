#!/usr/bin/env python3
"""Read-only checks for SVG, CSS, HTML and design token JSON files. Never fetches URLs.

Folders: .svg/.css/.html/.htm, and .json only when the name contains "token"; an explicit .json is always checked.
--taste adds the repeatable signs of a generated look (side stripe, gradient text, purple gradients, tiny or justified
text, emoji as icons, ...). Most of these rules follow the idea and ids of impeccable's detector (Apache-2.0,
github.com/pbakaus/impeccable, see THIRD_PARTY_NOTICES.md), written anew for plain text in Python. A hint is not an error:
a brand that uses one on purpose keeps it, with the reason in the report.
CSS checks are structural (brackets, strings, comments, declarations), not a full validator.
Exit codes: 0 clean, 1 findings, 2 bad input.
"""
import argparse
import json
import re
import sys
import xml.etree.ElementTree as ET
from html.parser import HTMLParser
from pathlib import Path

SUFFIXES = {".svg", ".css", ".html", ".htm", ".json"}
SKIP_DIRS = {"node_modules"}
LIMIT = 25
SVG = "{http://www.w3.org/2000/svg}"
PAIRS = {"}": "{", ")": "(", "]": "["}


def check_svg(text):
    try:
        root = ET.fromstring(text.encode("utf-8"))
    except ET.ParseError as error:
        return [(error.position[0], "svg syntax: %s" % error)]
    if root.tag not in (SVG + "svg", "svg"):
        return [(1, "svg root is not <svg>")]
    found = []
    if root.tag == "svg":
        found.append((1, "svg: missing xmlns=\"http://www.w3.org/2000/svg\""))
    box = root.get("viewBox")
    if box is None:
        found.append((1, "svg: missing viewBox"))
    else:
        try:
            numbers = [float(n) for n in re.split(r"[\s,]+", box.strip())]
        except ValueError:
            numbers = []
        if len(numbers) != 4 or not (numbers[2] > 0 and numbers[3] > 0):
            found.append((1, "svg: bad viewBox: " + box))
    titled = any(child.tag in (SVG + "title", "title") and (child.text or "").strip() for child in root)
    named = root.get("aria-label") or root.get("aria-labelledby") or root.get("aria-hidden") == "true"
    if not (titled or named):
        found.append((1, "a11y: svg needs <title>, aria-label or aria-hidden=\"true\""))
    return found


def luminance(color):
    digits = color.lstrip("#")
    if len(digits) == 3:
        digits = "".join(c * 2 for c in digits)
    parts = [int(digits[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    r, g, b = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in parts]
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def check_contrast(line, declarations):
    colors = {}
    for name, value in declarations:
        value = value.replace("!important", "").strip().lower()
        value = {"white": "#ffffff", "black": "#000000"}.get(value, value)
        if re.fullmatch(r"#(?:[0-9a-f]{3}|[0-9a-f]{6})", value):
            colors["background" if name == "background-color" else name] = value
    if "color" in colors and "background" in colors:
        low, high = sorted((luminance(colors["color"]), luminance(colors["background"])))
        ratio = (high + 0.05) / (low + 0.05)
        if ratio < 4.5:
            return [(line, "a11y: contrast %.1f:1 is under 4.5:1" % ratio)]
    return []


def check_css(text):
    found, stack, blocks = [], [], [[]]
    buffer, line, start, i = "", 1, 1, 0

    def statement(end):
        chunk = buffer.strip()
        if not chunk:
            return
        if end != "{" and not chunk.startswith("@"):
            name, colon, value = chunk.partition(":")
            if len(blocks) == 1 or not colon or not name.strip() or (not value.strip() and not name.startswith("--")):
                found.append((start, "css: bad declaration: " + " ".join(chunk.split())[:60]))
            else:
                blocks[-1].append((name.strip().lower(), value.strip()))

    while i < len(text):
        char = text[i]
        if text.startswith("/*", i):
            end = text.find("*/", i + 2)
            if end < 0:
                found.append((line, "css: unclosed comment"))
                break
            line += text.count("\n", i, end)
            i = end + 2
            continue
        if not buffer.strip():
            start = line
        if char in "\"'":
            quoted = re.compile(r"%s(?:\\.|[^\\\n%s])*%s" % (char, char, char), re.S).match(text, i)
            if not quoted:
                found.append((line, "css: unclosed string"))
                end = text.find("\n", i)
                i = len(text) if end < 0 else end
                continue
            buffer += quoted[0]
            line += quoted[0].count("\n")
            i = quoted.end()
            continue
        nested = bool(stack) and stack[-1][0] != "{"
        if char in "([" or (char == "{" and not nested):
            if char == "{":
                statement("{")
                blocks.append([])
                buffer = ""
            else:
                buffer += char
            stack.append((char, line))
        elif char in PAIRS:
            if not stack or stack[-1][0] != PAIRS[char]:
                found.append((line, "css: unmatched " + char))
            elif char == "}":
                statement("}")
                stack.pop()
                found += check_contrast(line, blocks.pop())
                buffer = ""
            else:
                stack.pop()
                buffer += char
        elif char == ";" and not nested:
            statement(";")
            buffer = ""
        else:
            buffer += char
        line += char == "\n"
        i += 1
    found += [(at, "css: unclosed " + char) for char, at in stack]
    if not stack and buffer.strip():
        found.append((start, "css: unfinished statement: " + " ".join(buffer.split())[:60]))
    plain = re.sub(r"/\*.*?\*/", "", text, flags=re.S)
    if re.search(r"outline\s*:\s*(?:none|0)\b", plain) and ":focus-visible" not in plain:
        found.append((1, "a11y: outline removed without a :focus-visible style"))
    if re.search(r"@keyframes|(?<![\w-])animation\s*:", plain) and "prefers-reduced-motion" not in plain:
        found.append((1, "a11y: animation without a prefers-reduced-motion rule"))
    return found


class Page(HTMLParser):
    def __init__(self):
        super().__init__()
        self.found = []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        line = self.getpos()[0]
        if tag == "html" and not attrs.get("lang"):
            self.found.append((line, "a11y: <html> needs lang"))
        if tag == "img" and "alt" not in attrs:
            self.found.append((line, "a11y: <img> needs alt (alt=\"\" if decorative)"))


def check_html(text):
    page = Page()
    page.feed(text)
    page.close()
    return page.found


def unique(pairs):
    keys = [k for k, _ in pairs]
    repeated = sorted({k for k in keys if keys.count(k) > 1})
    if repeated:
        raise ValueError("duplicate key: " + ", ".join(repeated))
    return dict(pairs)


def reject(constant):
    raise ValueError("not valid JSON: " + constant)


def check_json(text):
    try:
        data = json.loads(text, object_pairs_hook=unique, parse_constant=reject)
    except ValueError as error:
        return [(getattr(error, "lineno", 1), "json: %s" % error)]
    if not isinstance(data, dict):
        return [(1, "tokens: top level must be an object")]
    paths, aliases = set(), []

    def walk(node, path):
        paths.add(path)
        if isinstance(node, dict):
            for key, value in node.items():
                walk(value, path + (key,))
        elif isinstance(node, list):
            for value in node:
                walk(value, path + ("[]",))
        elif isinstance(node, str) and re.fullmatch(r"\{[^{}]+\}", node):
            aliases.append(node)

    walk(data, ())
    return [(1, "tokens: unresolved alias " + a) for a in aliases if tuple(a[1:-1].split(".")) not in paths]


def px(number, unit):
    return float(number) * (16 if unit.lower() in ("rem", "em") else 1)


TASTE = (
    ("side-tab", r"border-(?:left|right|inline-start)\s*:\s*(?:[3-9]|\d\d)px\s+solid\s+(?!transparent)", "a coloured stripe on one side of a card"),
    ("gradient-text", r"background-clip\s*:\s*text|bg-clip-text", "text filled with a gradient"),
    ("ai-color-palette", r"linear-gradient\([^)]*(?:#6366f1|#8b5cf6|#7c3aed|#a855f7|#667eea|#764ba2)|\bfrom-(?:purple|violet|indigo)-\d+[^\"']*\bto-(?:pink|blue|purple|violet|indigo|cyan)-\d+", "the stock purple gradient"),
    ("dark-glow", r"box-shadow\s*:[^;]*\b0\s+0\s+(?:[2-9]\d|\d{3})px[^;]*(?:rgba?\(|#)", "a coloured glow instead of a shadow"),
    ("bounce-easing", r"cubic-bezier\(\s*[\d.]+\s*,\s*-?[\d.]+\s*,\s*[\d.]+\s*,\s*(?:1\.[1-9]|[2-9])|\banimate-bounce\b", "bouncing motion"),
    ("pulsing-dot", r"\banimate-(?:pulse|ping)\b", "a pulsing decoration"),
    ("repeating-stripes-gradient", r"repeating-linear-gradient\(", "a striped background"),
    ("justified-text", r"text-align\s*:\s*justify|\btext-justify\b", "justified text leaves gaps"),
    ("extreme-negative-tracking", r"letter-spacing\s*:\s*-(?:0?\.0[5-9]|0?\.[1-9])\d*em", "letters pushed together"),
    ("marquee", r"<marquee\b|\banimate-marquee\b", "moving text"),
    ("hover-layout-shift", r":hover\s*\{[^}]*(?<![\w-])(?:width|height|margin|padding|font-size|border-width)\s*:", "the layout moves on hover"),
    ("focus-removed", r"\boutline-none\b(?![^\"']*focus)", "focus ring removed"),
    ("z-index", r"z-index\s*:\s*\d{4,}", "a z-index war"),
    ("emoji-icon", r"<(?:button|a|h[1-4]|li|span|div)[^>]*>\s*[\U0001F300-\U0001FAFF\u2728\u26A1\u2705]", "an emoji used as an icon"),
    ("theater-slop-phrase", r"(?i)>\s*(?:unlock your potential|elevate your \w+|supercharge your \w+|all-in-one (?:platform|solution)|혁신적인 솔루션|새로운 차원의)", "a stock headline"),
)
TASTE = tuple((ident, re.compile(pattern), why) for ident, pattern, why in TASTE)
TEXT_TAGS = r"(?:^|[},\s])(?:body|p|li|td|article|main)\b[^{}]*\{([^}]*)\}"


def taste(path):
    """[(line, message)] of generated-look hints in one .css, .html or .htm file."""
    if path.suffix.lower() not in (".css", ".html", ".htm"):
        return []
    text = path.read_text(encoding="utf-8-sig", errors="replace")
    plain = re.sub(r"/\*.*?\*/|<!--.*?-->", lambda m: re.sub(r"[^\n]", " ", m[0]), text, flags=re.S)
    line = lambda at: plain.count("\n", 0, at) + 1
    found = []
    for ident, pattern, why in TASTE:
        hits = list(pattern.finditer(plain))
        found += [(line(m.start() + (m[0].startswith("}"))), "taste: %s: %s" % (ident, why)) for m in hits[:3]]
    for m in re.finditer(r"font-size\s*:\s*([\d.]+)(px|rem|em)\b", plain):
        if px(*m.groups()) < 12:
            found.append((line(m.start()), "taste: tiny-text: %s%s is under 12px" % m.groups()))
    for m in re.finditer(TEXT_TAGS, plain):
        size = re.search(r"font-size\s*:\s*([\d.]+)(px|rem)\b", m[1])
        if size and px(*size.groups()) < 16:
            found.append((line(m.start(1)), "taste: body-size: body text of %s%s is under 16px" % size.groups()))
        lead = re.search(r"line-height\s*:\s*(0?\.\d+|1(?:\.[0-2]\d*)?)\s*(?:;|$)", m[1])
        if lead:
            found.append((line(m.start(1)), "taste: tight-leading: line-height %s for running text" % lead[1]))
    fonts = {f.strip(" '\"").lower() for m in re.finditer(r"font-family\s*:\s*([^;}]+)", plain) for f in m[1].split(",")[:1]} - {"inherit", "var(--font)"}
    if len(fonts) > 3:
        found.append((1, "taste: fonts: %d font families" % len(fonts)))
    colors = {c.lower() for c in re.findall(r"#[0-9a-fA-F]{6}\b", plain)}
    if len(colors) > 16 and "--" not in plain:
        found.append((1, "taste: no-tokens: %d colours and no CSS variables" % len(colors)))
    if path.suffix.lower() != ".css" and re.search(r"<head\b", plain, re.I) and "viewport" not in plain:
        found.append((1, "taste: viewport: no viewport meta, phones will shrink the page"))
    return found


CHECKS = {".svg": check_svg, ".css": check_css, ".html": check_html, ".htm": check_html, ".json": check_json}


def lint(path):
    try:
        text = path.read_text(encoding="utf-8-sig")
    except UnicodeDecodeError:
        return [(1, "not UTF-8 text")]
    return sorted(CHECKS[path.suffix.lower()](text), key=lambda item: item[0])


def collect(raw):
    path = Path(raw)
    if path.is_file() and path.suffix.lower() in SUFFIXES:
        return [path]
    if not path.is_dir():
        raise ValueError("not an .svg/.css/.html/.json file or folder: " + raw)
    files = []
    for item in sorted(path.rglob("*")):
        parts = item.relative_to(path).parts
        suffix = item.suffix.lower()
        if (item.is_file() and suffix in SUFFIXES and not any(p.startswith(".") or p in SKIP_DIRS for p in parts)
                and (suffix != ".json" or "token" in item.name.lower())):
            files.append(item)
    return files


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("paths", nargs="+")
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--taste", action="store_true", help="also report signs of a generated look (css, html)")
    args = parser.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    try:
        files = list(dict.fromkeys(f for raw in args.paths for f in collect(raw)))
        if not files:
            raise ValueError("no design files found")
        found = [{"path": f.as_posix(), "line": n, "message": m} for f in files
                 for n, m in sorted(lint(f) + (taste(f) if args.taste else []), key=lambda item: item[0])]
    except (OSError, ValueError, RecursionError) as error:
        print("design_lint: %s" % error, file=sys.stderr)
        return 2
    shown = found[:LIMIT - 2]
    if args.json:
        print(json.dumps({"files": len(files), "findings": shown, "omitted": len(found) - len(shown)},
                         ensure_ascii=False))
    else:
        print("%d files, %d findings" % (len(files), len(found)))
        for item in shown:
            print(("%(path)s:%(line)d %(message)s" % item)[:200])
        if len(found) > len(shown):
            print("... %d more omitted" % (len(found) - len(shown)))
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
