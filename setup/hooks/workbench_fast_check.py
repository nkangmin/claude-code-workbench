#!/usr/bin/env python3
"""PostToolUse(Edit|Write|MultiEdit) hook: a syntax check of the one file just edited.

Python is parsed, JSON, TOML (Python 3.11+) and XML (.xml .csproj .props .targets .svg) are loaded,
Markdown is checked for an unclosed code fence, UI files for a few design mistakes. Read-only, silent when the file passes, and it never
repeats the file's text. Files over 1 MB, JSON-with-comments files and XML with a DOCTYPE or ENTITY
declaration are skipped. Turn off with WORKBENCH_DISABLED_HOOKS=fastcheck.
"""
import ast
import json
import os
import re
import sys
import warnings
from xml.etree import ElementTree
from xml.parsers import expat

try:
    import tomllib
except ImportError:  # before Python 3.11
    tomllib = None

MAX_BYTES = 1_000_000
XML = (".xml", ".csproj", ".props", ".targets", ".svg")
DECLARATION = re.compile(r"<!(?:DOCTYPE|ENTITY)")
ENCODING = re.compile(rb"""^(?:\xef\xbb\xbf)?<\?xml[^>]*?encoding\s*=\s*["']([A-Za-z][\w.-]*)""")
JSONC_NAME = re.compile(r"(?:[tj]sconfig.*|\.devcontainer)\.json", re.I)
JSONC_DIRS = {".vscode", ".devcontainer"}
COMMENT_LINE = re.compile(r"^\s*(?://|/\*)", re.M)
QUOTE = re.compile(r"^ {0,3}(?:> ?)+")
LIST = re.compile(r"^\s*(?:[-*+]|\d{1,9}[.)])\s+")
FENCE = re.compile(r"^(\s*)(`{3,}|~{3,})(.*)$")


def python_error(raw):
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")  # warnings would quote the source
            ast.parse(raw)
    except SyntaxError as error:
        # messages may quote a name from the file; single characters such as '(' are kept
        message = re.sub(r"'[^']{2,}'|\"[^\"]{2,}\"", "'...'", str(error.msg))
        return "line %s, column %s: %s (checked with Python %d.%d; ignore this if the project targets another version)" % (
            (error.lineno or 1, error.offset or 1, message) + sys.version_info[:2])
    return None


def json_error(path, text):
    parts = re.split(r"[\\/]", path)
    if JSONC_NAME.fullmatch(parts[-1]) or JSONC_DIRS & set(parts[:-1]):
        return None
    if not text.strip() or COMMENT_LINE.search(text):
        return None
    try:
        json.loads(text)
    except json.JSONDecodeError as error:
        if text.startswith(("//", "/*"), error.pos):
            return None  # a comment at the end of a line
        return "line %d, column %d: %s" % (error.lineno, error.colno, error.msg)
    return None


def toml_error(text):
    try:
        tomllib.loads(text)
    except tomllib.TOMLDecodeError as error:
        # anything after a quote or bracket may be a name from the file
        message = str(error)
        place = re.search(r"\(at (line \d+, column \d+|end of document)\)$", message)
        what = re.split(r"[('\"]", message)[0].strip() or "syntax error"
        return "%s: %s" % (place[1], what) if place else what
    return None


def xml_error(raw):
    # dropping NUL bytes makes UTF-16 and UTF-32 declarations visible too
    if DECLARATION.search(raw.replace(b"\0", b"").decode("latin-1")):
        return None  # never expand entities
    try:
        try:
            ElementTree.fromstring(raw)
        except ValueError:  # expat cannot read multi-byte encodings such as EUC-KR itself
            text = raw.decode(ENCODING.match(raw)[1].decode("ascii"))
            if not DECLARATION.search(text):
                ElementTree.fromstring(text)
    except ElementTree.ParseError as error:
        line, column = error.position
        # the fixed text for the code, since error messages can quote names
        return "line %d, column %d: %s" % (line, column + 1, expat.ErrorString(error.code))
    return None


def markdown_error(text):
    opened = None  # (line number, fence, indent, quoted)
    in_list = in_comment = False
    for number, line in enumerate(text.split("\n"), 1):
        line = line.rstrip("\r")
        quote = QUOTE.match(line)
        body = line[quote.end():] if quote else line
        if opened and opened[3] and not quote:
            opened = None  # leaving a block quote ends its fence
        if opened:
            match = FENCE.match(body)
            if (match and match[2][0] == opened[1][0] and len(match[2]) >= len(opened[1])
                    and not match[3].strip() and len(match[1]) <= opened[2] + 3):
                opened = None
            continue
        if in_comment or body.lstrip().startswith("<!--"):
            in_comment = "-->" not in body
            continue
        item = LIST.match(body)
        if item:
            in_list, body = True, body[item.end():]
        elif body and not body[0].isspace():
            in_list = False
        match = FENCE.match(body)
        if match and (len(match[1]) <= 3 or in_list) and not (match[2][0] == "`" and "`" in match[3]):
            indent = len(match[1]) + (item.end() if item else 0)
            opened = (number, match[2], indent, bool(quote))
    if opened:
        return "line %d, column %d: code fence %s is never closed" % (opened[0], opened[2] + 1, opened[1][:10])
    return None


UI = (".css", ".scss", ".html", ".tsx", ".jsx", ".vue", ".svelte")
# The few design mistakes a regex can judge without guessing (from impeccable's detector).
DESIGN = (
    (r"<img\b(?![^>]*(?:\balt\s*=|\{\.\.\.))[^>]*>", "image without alt text"),
    (r"user-scalable\s*=\s*(?:no|0)|maximum-scale\s*=\s*1(?![.\d])", "page zoom is blocked"),
    (r"transition\s*:\s*all\b|\btransition-all\b", "transition on all properties; name the ones that change"),
    (r"background-clip\s*:\s*text|\bbg-clip-text\b", "gradient-filled text; use a solid colour"),
    (r"font-size\s*:\s*(?:[0-9]|1[01])(?:\.\d+)?px", "text smaller than 12px"),
)


def design_error(text):
    found = ["line %d: %s" % (text.count("\n", 0, m.start()) + 1, what)
             for rule, what in DESIGN for m in [re.search(rule, text)] if m]
    if re.search(r"outline\s*:\s*(?:none|0)\b", text) and "focus-visible" not in text:
        found.append("focus outline removed with no :focus-visible style")
    return "; ".join(found) or None


def check(path):
    """What is wrong with the file, or None."""
    ext = os.path.splitext(path)[1].lower()
    if ext not in (".py", ".json", ".md", ".toml") + XML + UI or not os.path.isfile(path) or os.path.getsize(path) > MAX_BYTES:
        return None
    with open(path, "rb") as f:
        raw = f.read(MAX_BYTES)
    if ext == ".py":
        return python_error(raw)
    if ext in XML:
        return xml_error(raw)
    if ext == ".toml" and tomllib is None:
        return None
    if ext in UI:
        return design_error(raw.decode("utf-8", "ignore"))
    text = raw.decode("utf-8-sig")
    if ext == ".toml":
        return toml_error(text)
    return json_error(path, text) if ext == ".json" else markdown_error(text)


def main():
    if {"fastcheck", "all"} & set(os.environ.get("WORKBENCH_DISABLED_HOOKS", "").replace(",", " ").split()):
        return 0
    try:
        data = json.loads(sys.stdin.buffer.read())
        path = os.path.join(data.get("cwd") or "", data["tool_input"]["file_path"])
        problem = check(path)
        if problem:
            name = " ".join(os.path.basename(path).split())
            print(json.dumps({"hookSpecificOutput": {
                "hookEventName": "PostToolUse",
                "additionalContext": "Workbench fast check: %s: %s\nFix it before going on." % (name, problem)}}))
    except Exception:
        return 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
