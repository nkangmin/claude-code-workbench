#!/usr/bin/env python3
"""Who owns which file, read from PLAN.md. Used by the orchestrate guard (trigger C) and tools/plan_check.py.

Two forms: an "Owned files:" list (a heading or line followed by bullets), or a part table with a part column,
a files column and optionally a depends-on column. Standard library only; reads files, writes nothing.
"""
import os
import re

OWNED_HEAD = re.compile(r"^\s*(?:#+\s*)?(?:\*\*)?(?:owned[ _-]?files?|file[ _-]?ownership|소유\s*파일)(?:\*\*)?\s*:?\s*(.*)$", re.I)
OWNED_PATH = re.compile(r"[\w@.*?/\\-]*[\w*/-]")
BULLET = re.compile(r"^\s*(?:[-*+]|\d+[.)])\s+")
ALIAS_LINE = re.compile(r"약칭|alias|abbrev", re.I)
ALIAS = re.compile(r"\b([A-Z])\s*=\s*`([^`]+)`")
BRACES = re.compile(r"\{([^{}]*)\}")
TOKEN = re.compile(r"(?:\{[^{}]*\}|[^,\s])+")  # a comma or space inside braces does not split
BOLD = re.compile(r"(?<![^\s,;])\*\*(?![/.\s*])(.+?)(?<![/\s*])\*\*(?![^\s,;:.])")  # markdown, not a "**" glob
# files that change together: an edit of one rewrites the other
PAIRS = (("package.json", "package-lock.json"), ("package.json", "yarn.lock"), ("package.json", "pnpm-lock.yaml"),
         ("package.json", "bun.lockb"), ("package.json", "bun.lock"), ("pyproject.toml", "poetry.lock"),
         ("pyproject.toml", "uv.lock"), ("pyproject.toml", "pdm.lock"), ("pipfile", "pipfile.lock"),
         ("cargo.toml", "cargo.lock"), ("go.mod", "go.sum"), ("gemfile", "gemfile.lock"),
         ("composer.json", "composer.lock"))


def owned_items(text):
    text = re.sub(r"\s*\([^)]*\)", "", text.replace("`", ""))  # "(new)", "(HOOKS appended)" are notes
    text = re.split(r"\s+(?:-\s|\u2014)", text)[0]
    text = BOLD.sub(r"\1", text)
    base = ""
    head, colon, rest = text.partition(":")
    if colon and head.strip().endswith("/") and "," not in BRACES.sub("", head) and " " not in head.strip():
        base, text = head.strip(), rest
    out = []
    for word in TOKEN.findall(text):
        for token in expand(word.strip(";")):
            if token and OWNED_PATH.fullmatch(token) and ("/" in token or "." in token or "*" in token or base):
                for path in expand(base + token):
                    out.append(re.sub(r"^(?:\./|/)+", "", path.replace("\\", "/")))  # ".github" keeps its dot
    return out


def lists(lines):
    """(heading above, patterns) for every Owned files list, in order."""
    title, name, found = "", "", None
    for line in lines:
        head = OWNED_HEAD.match(line)
        if found is not None and not head:
            if BULLET.match(line):
                found += owned_items(BULLET.sub("", line))
                continue
            if not line.strip() or line.startswith((" ", "\t")):
                continue
            yield name, found
            found = None
        if head:
            if found is not None:
                yield name, found
            name, found = title, owned_items(head.group(1))
        elif line.startswith("#"):
            title = line.lstrip("#").strip()
    if found is not None:
        yield name, found


def read_plan(path):
    with open(path, encoding="utf-8-sig") as f:
        return f.read(60000).splitlines()


def plan_owned(root, cwd):
    """Patterns from all Owned files lists of the nearest PLAN.md, or None when there is no list.

    A list is a heading or "Owned files:" line followed by bullets (or items after the colon). In a bullet,
    "dir/: a.py, b.py" means dir/a.py and dir/b.py; text after " (" or " - " is a note."""
    for folder in dict.fromkeys(f for f in (root, cwd) if f):
        try:
            lines = read_plan(os.path.join(folder, "PLAN.md"))
        except OSError:
            continue
        union = list(dict.fromkeys(path for _, found in lists(lines) for path in found))
        if union:
            return union
    return None


def expand(pattern):
    """a/{b,c}.py -> a/b.py, a/c.py"""
    m = BRACES.search(pattern)
    if not m:
        return [pattern]
    return [x for choice in m.group(1).split(",") for x in expand(pattern[:m.start()] + choice.strip() + pattern[m.end():])]


def cell_paths(cell, aliases):
    """The paths of one table cell. With backticks only the quoted tokens count (the rest is prose).
    Raises ValueError for a path with "," or ";" (scope lists are comma separated) or with a space."""
    quoted = re.findall(r"`([^`]+)`", cell)
    if not quoted:
        quoted = owned_items(cell)
    out = []
    for token in quoted:
        for path in expand(token.strip().replace("\\", "/")):
            head, slash, rest = path.partition("/")
            if head in aliases:
                path = aliases[head].rstrip("/") + slash + rest
            if re.search(r"[,;\s{}]", path):
                raise ValueError("path with a comma, semicolon, space or brace: %r" % path)
            if "/" in path or "." in path or "*" in path:
                out.append(path)
    return out


def row_cells(line):
    return [c.strip() for c in line.strip().strip("|").split("|")]


def column(header, *words):
    for word in words:
        for i, cell in enumerate(header):
            if re.search(word, cell, re.I):
                return i
    return None


def table_parts(lines):
    """[(part, patterns, names it depends on)] from the first table with a part and a files column, else []."""
    aliases = {}
    for line in lines:
        if ALIAS_LINE.search(line):
            aliases.update(ALIAS.findall(line))
    for i, line in enumerate(lines):
        if not line.lstrip().startswith("|"):
            continue
        header = row_cells(line)
        part = column(header, r"^\W*(?:part|파트)")
        files = column(header, r"owned|\bfiles?\b|파일", r"담당")
        deps = column(header, r"depend|의존|\bafter\b")
        if part is None or files is None or part == files:
            continue
        rows = []
        for row in lines[i + 1:]:
            if not row.lstrip().startswith("|"):
                break
            cells = row_cells(row)
            if all(re.fullmatch(r":?-*:?", c) for c in cells):
                continue
            if len(cells) != len(header):
                raise ValueError("table row with %d cells, header has %d" % (len(cells), len(header)))
            rows.append((cells[part], cell_paths(cells[files], aliases),
                         "" if deps is None else re.sub(r"\([^)]*\)", "", cells[deps])))
        names = [r[0] for r in rows]
        if len(set(names)) != len(names):
            raise ValueError("a part is listed twice")
        return [(name, paths, {n for n in names if n != name and (
            re.search(r"전부|\ball\b", after, re.I) or re.search(r"(?<!\w)%s(?!\w)" % re.escape(n), after))})
            for name, paths, after in rows]
    return []


def parts(lines):
    """[(part, patterns, depends on)] from the part table, else one part per Owned files list."""
    found = table_parts(lines)
    if found:
        return found
    out = []
    for n, (title, paths) in enumerate(lists(lines), 1):
        name = title or "part%d" % n
        if any(name == other[0] for other in out):
            name = "%s #%d" % (name, n)
        out.append((name, paths, set()))
    return out


def segments_meet(a, b):
    """True if some name matches both globs ("*", "?"; a [..] class counts as "?")."""
    a, b = (re.sub(r"\[[^\]]+\]", "?", x) for x in (a, b))
    seen = {(0, 0)}
    todo = [(0, 0)]
    while todo:
        i, j = todo.pop()
        if i == len(a) and j == len(b):
            return True
        step = []
        if i < len(a) and a[i] == "*":
            step += [(i + 1, j)] + ([(i, j + 1)] if j < len(b) else [])
        if j < len(b) and b[j] == "*":
            step += [(i, j + 1)] + ([(i + 1, j)] if i < len(a) else [])
        if i < len(a) and j < len(b) and "*" not in (a[i], b[j]) and (a[i] == b[j] or "?" in (a[i], b[j])):
            step.append((i + 1, j + 1))
        for state in step:
            if state not in seen:
                seen.add(state)
                todo.append(state)
    return False


def overlap(a, b):
    """True if two scope patterns can name the same file: "**" crosses folders, a folder covers its content."""
    a, b = ([s for s in x.lower().split("/") if s] for x in (a, b))

    def meet(i, j):
        if i == len(a) or j == len(b):
            done, at, other, k = (a, i, b, j) if i == len(a) else (b, j, a, i)
            folder = at and not re.search(r"[*?\[]", done[at - 1])  # a literal last name may be a folder
            return bool(folder) or all(s == "**" for s in other[k:])
        if a[i] == "**":
            return meet(i + 1, j) or meet(i, j + 1)
        if b[j] == "**":
            return meet(i, j + 1) or meet(i + 1, j)
        return segments_meet(a[i], b[j]) and meet(i + 1, j + 1)

    return meet(0, 0)


def partners(pattern):
    """The lockfile or manifest paired with this path, in the same folder."""
    folder, slash, name = pattern.rpartition("/")
    name = name.lower()
    return [folder + slash + y for pair in PAIRS for x, y in (pair, pair[::-1]) if x == name]


def collisions(found):
    """(part, pattern, part, pattern) for every clash between parts that may run at the same time.

    A part that depends on another, directly or not, runs after it, so the two may share files."""
    deps = {name: set(after) for name, _, after in found}
    for _ in found:
        for after in deps.values():
            after.update(*[deps.get(n, ()) for n in list(after)])
    out = []
    for i, (one, mine, _) in enumerate(found):
        for two, theirs, _ in found[i + 1:]:
            if (one in deps[two]) != (two in deps[one]):
                continue  # ordered one way only; a cycle orders nothing
            for x in mine:
                for y in theirs:
                    if overlap(x, y) or any(overlap(p, y) for p in partners(x)) \
                            or any(overlap(x, p) for p in partners(y)):
                        out.append((one, x, two, y))
    return out
