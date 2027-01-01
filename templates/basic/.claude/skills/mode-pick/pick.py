#!/usr/bin/env python3
"""Two-stage checkbox picker for the work modes: prints AskUserQuestion payloads and records the choice.

  stage1 MODE                 the categories (plus a recent-combination question when there is one)
  stage2 MODE CATEGORY...     sub-task checkboxes, two questions per category, two categories per call
  save MODE NAME... | --recent   write workbench-state/active-task.json and recent-picks.json
  detect [DIR]                programming languages from repo manifests
Never writes <claude dir>/mode: the mode is set by mode_backup.py apply-plan after the user confirms.
Output is one JSON value; exit 2 = bad input, nothing written."""
import argparse
import json
import os
import sys
import time
from pathlib import Path

MANIFESTS = {"pyproject.toml": "python", "setup.py": "python", "requirements.txt": "python", "Pipfile": "python",
             "package.json": "javascript", "tsconfig.json": "typescript", "go.mod": "go", "Cargo.toml": "rust",
             "pom.xml": "java", "build.gradle": "java", "build.gradle.kts": "kotlin", "Gemfile": "ruby",
             "composer.json": "php", "Package.swift": "swift", "CMakeLists.txt": "c/c++", "pubspec.yaml": "dart"}
SUFFIXES = {".csproj": "csharp", ".sln": "csharp"}
SKIP = {"node_modules", "vendor", "venv", "dist", "build", "target"}
TEXT = {
    "en": {"recent": "Recent combination", "again": "Pick again", "again_d": "Choose categories now",
           "recent_q": "Use the recent combination or pick again?", "recent_h": "Recent",
           "cat_q": "Which areas? (%d/%d)", "cat_h": "Areas %d", "sub_q": "%s: which tasks? (%d/2)"},
    "ko": {"recent": "최근 조합", "again": "새로 고르기", "again_d": "분류를 지금 고릅니다",
           "recent_q": "최근 조합을 쓸까요, 새로 고를까요?", "recent_h": "최근",
           "cat_q": "어떤 작업인가요? (%d/%d)", "cat_h": "분류 %d", "sub_q": "%s: 세부 작업을 고르세요 (%d/2)"},
}


def chosen_lang(code=None):
    """(language tag, "ko" or "en" for the built-in texts): the given one, else what workbench_lang.py stored."""
    import importlib.util
    path = Path(__file__).resolve().parents[2] / "hooks" / "workbench_lang.py"
    if not path.is_file():
        return code or "en", "ko" if str(code).lower().startswith("ko") else "en"
    spec = importlib.util.spec_from_file_location("workbench_lang", path)
    lang = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(lang)
    tag = lang.normal(code) or lang.current()
    return tag, lang.table(tag)


def spoken(result, tag):
    """Names the language Claude has to translate the texts into, when it has no built-in texts."""
    return result if tag in ("ko", "en") or not isinstance(result, dict) else dict(result, translate_to=tag)


def taxonomy():
    return json.loads((Path(__file__).with_name("taxonomy.json")).read_text(encoding="utf-8"))


def read_json(path):
    try:
        value = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return {}
    return value if isinstance(value, dict) else {}


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name + ".tmp")
    temp.write_bytes(json.dumps(value, ensure_ascii=False).encode("utf-8"))
    os.replace(temp, path)


def question(text, header, options, multi=True):
    return {"question": text, "header": header, "multiSelect": multi,
            "options": [{"label": label, "description": about} for label, about in options]}


def halves(items):
    middle = (len(items) + 1) // 2
    return items[:middle], items[middle:]


def pages(items):
    """Four options a question; spread evenly so none is left with a single option."""
    count = (len(items) + 3) // 4
    size, extra = divmod(len(items), count)
    ends = [n * size + min(n, extra) for n in range(count + 1)]
    return [items[a:b] for a, b in zip(ends, ends[1:])]


def resolve(categories, names):
    """Names (either language, or a category id) -> [(category, [subs])] in taxonomy order; unknown names."""
    wanted = {n.strip().casefold() for n in names if n.strip()}
    used, picked = set(), []
    for cat in categories:
        own = wanted & {cat["id"], cat["en"].casefold(), cat["ko"].casefold()}
        subs = []
        for sub in cat["subs"]:
            hit = wanted & {sub["en"].casefold(), sub["ko"].casefold()}
            if hit:
                subs.append(sub)
                used |= hit
        if own or subs:
            picked.append((cat, subs))
            used |= own
    return picked, sorted(wanted - used)


def labels(picked, lang):
    return [label for cat, subs in picked for label in [cat[lang]] + [s[lang] for s in subs]]


def stage1(categories, recent, lang):
    words, calls = TEXT[lang], []
    if recent:
        about = " > ".join(labels(recent, lang))[:200]
        calls.append({"questions": [question(words["recent_q"], words["recent_h"], [
            (words["recent"], about), (words["again"], words["again_d"])], multi=False)]})
    calls.append({"questions": [
        question(words["cat_q"] % (n, len(pages(categories))), words["cat_h"] % n,
                 [(c[lang], " / ".join(s[lang] for s in c["subs"][:3])) for c in part])
        for n, part in enumerate(pages(categories), 1)]})
    return {"recent": labels(recent, lang) if recent else None, "calls": calls}


def stage2(picked, lang):
    words, questions = TEXT[lang], []
    for cat, _ in picked:
        for n, part in enumerate(halves(cat["subs"]), 1):
            questions.append(question(words["sub_q"] % (cat[lang], n), "%s %d" % (cat["short"][lang], n),
                                      [(s[lang], cat[lang]) for s in part]))
    return {"calls": [{"questions": questions[i:i + 4]} for i in range(0, len(questions), 4)]}


def detect(folder):
    """Manifests in the folder and its direct subfolders."""
    root = Path(folder)
    if not root.is_dir():
        raise ValueError("not a folder: %s" % folder)
    found = {}
    folders = [root] + sorted(p for p in root.iterdir()
                              if p.is_dir() and not p.name.startswith(".") and p.name not in SKIP)
    for place in folders:
        try:
            files = sorted(p for p in place.iterdir() if p.is_file())
        except OSError:
            continue
        for path in files:
            language = MANIFESTS.get(path.name) or SUFFIXES.get(path.suffix.lower())
            if language:
                found.setdefault(language, path.relative_to(root).as_posix())
    return {"languages": sorted(found), "manifests": found}


def run(args):
    if args.command == "detect":
        return detect(args.target or ".")
    every = taxonomy()
    if args.target not in every:
        raise ValueError("MODE must be one of: %s" % ", ".join(every))
    categories, lang = every[args.target], args.lang
    state = Path(args.claude_dir).expanduser() / "workbench-state"
    history = read_json(state / "recent-picks.json")
    stored = history.get(args.target)
    recent = resolve(categories, [str(n) for n in stored])[0] if isinstance(stored, list) else []
    if args.command == "stage1":
        return stage1(categories, recent, lang)
    if args.command == "save" and args.recent:
        if not recent:
            raise ValueError("no recent combination for this mode")
        picked = recent
    else:
        picked, unknown = resolve(categories, args.names)
        if unknown:
            raise ValueError("unknown names: %s" % ", ".join(unknown))
        if not picked:
            raise ValueError("nothing selected")
    if args.command == "stage2":
        return stage2(picked, lang)
    task = {"mode": args.target, "path": labels(picked, lang), "ts": int(time.time())}
    write_json(state / "active-task.json", task)
    history[args.target] = labels(picked, "en")  # language-independent
    write_json(state / "recent-picks.json", history)
    return task


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("command", choices=("stage1", "stage2", "save", "detect"))
    ap.add_argument("target", nargs="?", help="MODE, or the folder for detect")
    ap.add_argument("names", nargs="*", help="chosen category and sub-task labels")
    ap.add_argument("--recent", action="store_true", help="save: reuse the recent combination")
    ap.add_argument("--lang", help="ko, en or another language; default: the stored one")
    ap.add_argument("--claude-dir", default=os.environ.get("CLAUDE_CONFIG_DIR") or "~/.claude")
    args = ap.parse_intermixed_args(argv)
    tag, args.lang = chosen_lang(args.lang)
    try:
        result, code = run(args), 0
        if args.command in ("stage1", "stage2"):
            result = spoken(result, tag)
    except (ValueError, OSError) as error:
        result, code = {"error": str(error)}, 2
    sys.stdout.buffer.write((json.dumps(result, ensure_ascii=False) + "\n").encode("utf-8"))
    return code


if __name__ == "__main__":
    sys.exit(main())
