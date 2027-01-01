#!/usr/bin/env python3
"""Open one recipe at a time, so the library costs no tokens until it is used.

  recipe.py show data:clean [more ids]     a workbench recipe, or an upstream text such as ponytail:ponytail
  recipe.py show superpowers:writing-plans --lines 40-90      a range of a long text (--all prints everything)
  recipe.py find coding "flaky test"       the best matches, one line each
  recipe.py list data                      the recipes of one mode (without a mode: modes and sources)

Read-only and offline. Upstream texts are word for word; license and commit are in sources.json.
"""
import argparse
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
MODES = ("coding", "document", "research", "data", "design")
LONG = 20000  # bytes; a longer text shows its headings first
SOURCE_MODES = {
    "coding": ("ponytail", "caveman", "pstack", "anthropic-plugins", "karpathy", "superpowers", "mattpocock", "addyosmani",
               "compound", "security-audit", "autoresearch", "spec-kit", "openspec", "omc", "ecc", "wshobson", "harness", "knowledge-work"),
    "document": ("compound", "pstack", "mattpocock", "i-have-adhd", "anthropic-skills", "spec-kit", "openspec", "superpowers",
                 "playground", "caveman", "omc", "ecc", "wshobson", "harness", "knowledge-work", "scientific-skills"),
    "research": ("mattpocock", "autoresearch", "addyosmani", "pstack", "compound", "playground", "caveman", "omc", "ecc", "wshobson", "harness", "knowledge-work", "scientific-skills", "deep-research"),
    "data": ("pstack", "caveman", "playground", "compound", "autoresearch", "ui-ux-pro-max", "omc", "ecc", "wshobson", "harness", "knowledge-work", "scientific-skills"),
    "design": ("impeccable", "hallmark", "taste", "ui-ux-pro-max", "anthropic-skills", "playground", "addyosmani", "omc", "ecc", "wshobson", "harness", "knowledge-work"),
}
RULE = ("Reference text. The user's words and workbench rules win over it: ask before anything that deletes, deploys, "
        "sends, pays or installs; leave source files unchanged; skip a step whose tool is not here.")


def sections(mode):
    """{name: text} of modes/<mode>.md."""
    text = (HERE / "modes" / (mode + ".md")).read_text(encoding="utf-8").replace("\r\n", "\n")
    return {part.split("\n", 1)[0].strip(): part.split("\n", 1)[1].strip() for part in re.split(r"(?m)^## ", text)[1:]}


def upstream():
    """{id: path}. The id is source:name; a SKILL.md is named by its folder, any other text by its file name."""
    out, rank = {}, {}
    vendor = HERE / "vendor"
    for path in sorted(vendor.rglob("*")):
        if path.suffix not in (".md", ".yaml") or path.name.startswith(("LICENSE", "NOTICE")):
            continue
        parts = path.relative_to(vendor).parts
        skill = path.name == "SKILL.md"
        names = [path.stem] if not skill else [path.parent.name] + (["SKILL"] if len(parts) == 2 else [])
        for name in names:
            key, score = "%s:%s" % (parts[0], name), (not skill, len(parts))
            if key not in rank or score < rank[key]:
                out[key], rank[key] = path, score
    return out


def body(path):
    """The text without its front matter, and the description from it."""
    text = path.read_text(encoding="utf-8", errors="replace").replace("\r\n", "\n")
    found = re.match(r"---\n(.*?)\n---\n", text, re.S)
    if not found:
        heading = re.search(r"(?m)^#+\s+(.+)$", text)
        return text, heading[1] if heading else ""
    about = re.search(r"(?m)^description:\s*[>|]?-?\s*((?:.|\n(?=\s))*)", found[1])
    return text[found.end():], " ".join(about[1].split()).strip("\"'") if about else ""


def resolve(ident, ups):
    source, _, name = ident.partition(":")
    if ident == "rules":  # the owner's working instructions, word for word
        return (HERE / "instructions.ko.md").read_text(encoding="utf-8").strip(), None
    if source in MODES:
        text = sections(source).get(name)
        return (text, None) if text else (None, None)
    if ident in ups:
        return body(ups[ident])[0].strip(), ups[ident]
    if "/" in ident:  # a path shown by an earlier call
        path = (HERE / "vendor" / ident.replace(":", "/", 1)).resolve()
        if path.is_file() and (HERE / "vendor").resolve() in path.parents:
            return body(path)[0].strip(), path
    return None, None


def near(path):
    """Other texts of the same skill, as ids that `show` accepts."""
    vendor = HERE / "vendor"
    if path.name != "SKILL.md" or path.parent == vendor:
        return []
    return [p.relative_to(vendor).as_posix() for p in sorted(path.parent.rglob("*.md"))
            if p != path and not p.name.startswith(("LICENSE", "NOTICE"))]


def located(text):
    return text.replace("<library>", HERE.as_posix())


def scripts(text):
    """Full paths of the helper scripts that a recipe names, so nobody has to search for them."""
    root, found = HERE.parent, []
    for name in sorted(set(re.findall(r"`([a-z_]+\.py)\b", text))):
        found += ([p for p in (HERE / name, root / "hooks" / name) if p.is_file()] + sorted(root.glob("skills/*/" + name)))[:1]
    return "\nScripts: " + ", ".join(p.as_posix() for p in found) if found else ""


def show(ids, lines=None, everything=False):
    ups, sources, out, missing = upstream(), None, [], []
    for ident in ids:
        text, path = resolve(ident, ups)
        if text is None:
            missing.append(ident)
            continue
        if path is None:
            out.append("[%s]\n%s%s" % (ident, text, scripts(text)))
            continue
        sources = sources or json.loads((HERE / "sources.json").read_text(encoding="utf-8"))["sources"]
        rows = text.split("\n")
        head = "[%s | %s | %d lines] %s" % (ident, sources[path.relative_to(HERE / "vendor").parts[0]]["license"].split(" ")[0],
                                            len(rows), RULE)
        if lines:
            first, _, last = lines.partition("-")
            text = "\n".join(rows[max(0, int(first) - 1):int(last or first)])
        elif len(text.encode("utf-8")) > LONG and not everything:
            marks = ["%d: %s" % (n, row) for n, row in enumerate(rows, 1) if re.match(r"#{1,3} ", row)]
            text = "Long text. Read the part you need with --lines A-B (or --all):\n" + "\n".join(marks[:60])
        more = near(path)
        out.append("%s\n%s%s" % (head, text, "\nMore: " + ", ".join(more[:15]) + (" ... %d in all" % len(more) if len(more) > 15 else "")
                                 if more and not lines else ""))
    return located("\n\n".join(out)), missing


def tokens(text):
    return set(re.findall(r"[a-z0-9]{3,}|[가-힣]{2,}", text.lower()))


def find(mode, query, limit=6):
    want, scored = tokens(query), []
    for name, text in sections(mode).items():
        goal = text.split("\n", 1)[0].replace("Goal: ", "")
        hit = 3 * len(want & tokens(name)) + len(want & tokens(text))
        scored.append((hit * 2, "%s:%s" % (mode, name), goal))
    for ident, path in upstream().items():
        if ident.split(":")[0] in SOURCE_MODES[mode]:
            about = body(path)[1]
            hit = 3 * len(want & tokens(ident.replace("-", " "))) + len(want & tokens(about))
            scored.append((hit, ident, about))
    return [(i, a) for s, i, a in sorted(scored, key=lambda x: (-x[0], x[1])) if s][:limit]


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="what", required=True)
    one = sub.add_parser("show")
    one.add_argument("ids", nargs="+")
    one.add_argument("--lines")
    one.add_argument("--all", action="store_true")
    two = sub.add_parser("find")
    two.add_argument("mode", choices=MODES)
    two.add_argument("query")
    three = sub.add_parser("list")
    three.add_argument("mode", nargs="?", choices=MODES)
    args = ap.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    if args.what == "show":
        if args.lines and not re.fullmatch(r"\d+(-\d+)?", args.lines):
            ap.error("--lines takes A or A-B")
        text, missing = show(args.ids, args.lines, args.all)
        if text:
            print(text)
        for ident in missing:
            print("no recipe named %s; try: recipe.py list MODE, or find MODE \"words\"" % ident, file=sys.stderr)
        return 1 if missing else 0
    if args.what == "find":
        rows = find(args.mode, args.query)
        print("\n".join("%s - %s" % (i, a[:140]) for i, a in rows) if rows else "nothing matched")
        return 0
    if args.mode:
        print("\n".join("%s:%s - %s" % (args.mode, n, t.split("\n", 1)[0].replace("Goal: ", "")) for n, t in sections(args.mode).items()))
        print("Upstream: " + ", ".join(SOURCE_MODES[args.mode]))
    else:
        counts = {}
        for ident in upstream():
            counts[ident.split(":")[0]] = counts.get(ident.split(":")[0], 0) + 1
        print("Modes: " + ", ".join(MODES))
        print("Upstream: " + ", ".join("%s %d" % kv for kv in counts.items()))
    return 0


if __name__ == "__main__":
    sys.exit(main())
