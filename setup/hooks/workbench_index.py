#!/usr/bin/env python3
"""A compact structural index of a file, so a denied whole-file Read can be followed by one ranged Read.

No hook of its own: workbench_read_guard puts the result in its refusal. At most CAP characters, no string
literal or value is copied out (only names), and secret-looking column or key names are masked.
"""
import ast
import csv
import io
import json
import os
import re
import sys

CAP = 450
MAX_LINES = 15
HEAD = 64 * 1024
SECRET_NAME = re.compile(r"pass|pwd|token|secret|key|e[-_ ]?mail|ssn|credential|auth|cookie"
                         r"|card|iban|acct|account|phone|(?<![a-z])cc(?![a-z])|(?<![a-z])cc_?num", re.I)
CODE = {".py", ".ts", ".tsx", ".js", ".jsx", ".go", ".rs", ".java", ".cs"}
DOC = {".md", ".markdown", ".rst"}
TABLE = {".csv", ".tsv", ".jsonl", ".ndjson", ".json"}
HEADING = re.compile(r"^(#{1,3})\s+(.+?)\s*#*\s*$")
RST_RULE = re.compile(r"^([=\-~^#*+])\1{2,}\s*$")
DECL = re.compile(r"^\s*(?:export\s+)?(?:default\s+)?(?:pub(?:\([\w:]+\))?\s+)?(?:public\s+|private\s+|protected\s+|internal\s+|static\s+)*"
                  r"(?:async\s+)?(?:abstract\s+|sealed\s+|partial\s+)*(?:class|interface|struct|enum|trait|impl|func|fn|function|type)\s+"
                  r"(?:\([^)]*\)\s*)?([A-Za-z_$][\w$]*)")
MAX_BYTES = 2_000_000


def fit(lines, tail=""):
    """Join lines under CAP characters, dropping the end with a count."""
    out, used = [], len(tail) + 12
    for i, line in enumerate(lines):
        if used + len(line) + 1 > CAP:
            out.append("+%d more" % (len(lines) - i))
            break
        out.append(line)
        used += len(line) + 1
    return "; ".join(out) + tail


def masked(name):
    return "***" if SECRET_NAME.search(name) else name[:30]


def code_index(path, text, ext):
    """Top-level classes and functions (methods are folded into their class) as Lstart-end name."""
    total = text.count("\n") + 1
    found = []
    if ext == ".py":
        try:
            tree = ast.parse(text)
        except (SyntaxError, ValueError, RecursionError, MemoryError):
            tree = None
        if tree is not None:
            for node in tree.body:
                if isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
                    start = min([node.lineno] + [d.lineno for d in node.decorator_list])
                    found.append((start, node.end_lineno, ("class " if isinstance(node, ast.ClassDef) else "") + node.name))
    if not found:
        starts = []
        for number, line in enumerate(text.split("\n"), 1):
            m = DECL.match(line)
            if m and (not line[:1].isspace() or ext in (".java", ".cs")):
                starts.append((number, m.group(1)))
        for i, (number, name) in enumerate(starts):
            end = starts[i + 1][0] - 1 if i + 1 < len(starts) else total
            found.append((number, end, name))
    lines = ["L%d-%d %s" % (a, b, name[:40]) for a, b, name in found[:MAX_LINES]]
    if len(found) > MAX_LINES:
        lines.append("+%d more" % (len(found) - MAX_LINES))
    return fit(lines)


def doc_index(text, ext):
    lines = text.split("\n")
    found = []
    for number, line in enumerate(lines, 1):
        if ext == ".rst":
            if number < len(lines) and line.strip() and RST_RULE.match(lines[number]) and not RST_RULE.match(line):
                found.append("L%d %s" % (number, line.strip()[:50]))
        else:
            m = HEADING.match(line)
            if m:
                found.append("L%d %s %s" % (number, m.group(1), m.group(2)[:50]))
    if len(found) > MAX_LINES:
        found = found[:MAX_LINES] + ["+%d more" % (len(found) - MAX_LINES)]
    return fit(found)


def data_index(path, size, ext):
    """Row estimate and masked column or key names from the first 64 KB; values are never copied."""
    with open(path, "rb") as f:
        head = f.read(HEAD).decode("utf-8", "replace")
    lines = head.split("\n")
    complete = size <= HEAD
    names = []
    if ext in (".csv", ".tsv"):
        try:
            names = next(csv.reader(io.StringIO(lines[0]), delimiter="\t" if ext == ".tsv" else ","), [])
        except csv.Error:
            names = []
    elif ext in (".jsonl", ".ndjson"):
        try:
            obj = json.loads(lines[0])
            names = list(obj) if isinstance(obj, dict) else []
        except ValueError:
            names = []
    else:
        names = list(dict.fromkeys(re.findall(r'"([^"\\\n]{1,40})"\s*:', head)))[:12]
    body = [l for l in lines[1:] if l]
    if ext == ".json":
        rows = "json"
    elif complete:
        rows = "%d rows" % (len([l for l in lines if l]) - (1 if ext in (".csv", ".tsv") else 0))
    else:
        avg = max(1, sum(len(l) + 1 for l in body) // max(1, len(body)))
        rows = "~%d rows" % (size // avg)
    cols = ", ".join(masked(str(n)) for n in names[:12])
    return fit(["%s, cols: %s" % (rows, cols or "?"), "run: data_profile.py <file>"])


def build(path, size, ext):
    """The index text for a file, or "" when none can be made."""
    try:
        if ext in TABLE:
            return data_index(path, size, ext)
        if ext in CODE or ext in DOC:
            with open(path, "rb") as f:
                text = f.read(MAX_BYTES).decode("utf-8", "replace")
            return doc_index(text, ext) if ext in DOC else code_index(path, text, ext)
    except Exception:
        return ""
    return ""


if __name__ == "__main__":
    target = sys.argv[1]
    print(build(target, os.path.getsize(target), os.path.splitext(target)[1].lower()))
