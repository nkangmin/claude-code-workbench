#!/usr/bin/env python3
"""PreToolUse(Edit|Write|MultiEdit|NotebookEdit) hook: keep file edits inside a declared scope.

Silent unless a scope is active:
  WORKBENCH_READONLY=1        every edit is denied
  WORKBENCH_OWNED_FILES       relative paths or globs, separated by commas or os.pathsep
  .claude/edit-scope.json    {"allow": [...], "deny": [...]} in the project folder; deny wins
With both WORKBENCH_OWNED_FILES and an "allow" list, a path must match both. "*" and "?" stay inside
one folder, "**" crosses folders, and a folder name covers everything in it.

The project folder is CLAUDE_PROJECT_DIR (the payload cwd may be a subfolder). Without it, it is the
nearest folder from cwd upwards that has a scope file, looking no higher than the .git root; else cwd.
Paths are resolved with realpath first, so "..", symlinks and junctions that leave the project are
denied while a scope is active, and so are edits to any scope or Claude settings file.

This covers the edit tools only: shell commands (Bash, PowerShell) can still write any file.
Turn off with WORKBENCH_DISABLED_HOOKS=editguard.
"""
import json
import os
import re
import sys

SCOPE_FILE = ".claude/edit-scope.json"


class BadScope(ValueError):
    pass


def patterns(entries):
    """Entries as clean relative patterns with forward slashes."""
    if not isinstance(entries, list) or not all(isinstance(e, str) and e.strip() for e in entries):
        raise BadScope("\"allow\" and \"deny\" must be lists of non-empty strings")
    cleaned = []
    for entry in entries:
        text = entry.strip().replace("\\", "/")
        if text.startswith("/") or re.match(r"[A-Za-z]:", text):
            raise BadScope("paths must be relative to the project folder")
        cleaned.append("/".join(part for part in text.split("/") if part not in ("", ".")) or "**")
    return cleaned


def scope_file_lists(path):
    """(allow or None, deny) from the scope file."""
    try:
        with open(path, encoding="utf-8-sig") as f:
            data = json.load(f)
    except (OSError, ValueError):
        raise BadScope("it cannot be read as JSON")
    if not isinstance(data, dict) or set(data) - {"allow", "deny"}:
        raise BadScope("it must be an object with only \"allow\" and \"deny\"")
    return (patterns(data["allow"]) if "allow" in data else None), patterns(data.get("deny", []))


def translate(pattern):
    """A regular expression for a glob in which only ** crosses folders."""
    out = ""
    for token in re.findall(r"\*\*/|\*\*|\*|\?|\[!?\]?[^\]/]*\]|.", pattern, re.S):
        if token == "**/":
            out += "(?:.*/)?"
        elif token == "**":
            out += ".*"
        elif token == "*":
            out += "[^/]*"
        elif token == "?":
            out += "[^/]"
        elif len(token) > 1:
            body = token[1:-1].replace("\\", "\\\\")
            out += "[%s]" % ("^" + body[1:] if body.startswith("!") else "\\" + body if body.startswith("^") else body)
        else:
            out += re.escape(token)
    return out


def matches(rel, entries, fold, broad=False):
    """True if the path, or a folder above it, matches one of the patterns. broad (deny lists): a glob
    also covers everything below what it matches, and one without "/" matches a name at any depth."""
    flags = re.S | (re.I if fold else 0)
    parts = rel.split("/")
    names = ["/".join(parts[:n]) for n in range(1, len(parts) + 1)]
    for entry in entries:
        literal = re.compile(re.escape(entry), flags)  # app/[id]/page.tsx names itself
        if any(literal.fullmatch(name) for name in names):
            return True
        glob = re.compile(translate(entry), flags)
        # "src/*" means direct children only; a glob without a final wildcard may name a folder
        last = entry.rsplit("/", 1)[-1]
        tried = names if broad or "*" not in last else names[-1:]
        if broad and "/" not in entry.rstrip("/") and ("*" in entry or "?" in entry):
            tried = tried + parts
        if any(glob.fullmatch(name) for name in tried):
            return True
    return False


def project_root(cwd):
    """The folder whose scope file covers cwd when CLAUDE_PROJECT_DIR is unset."""
    folder = os.path.realpath(cwd)
    while not os.path.lexists(os.path.join(folder, *SCOPE_FILE.split("/"))):
        parent = os.path.dirname(folder)
        if parent == folder or os.path.lexists(os.path.join(folder, ".git")):
            return cwd
        folder = parent
    return folder


def check(data):
    """(English, Korean) reason to deny this edit, or None."""
    readonly = os.environ.get("WORKBENCH_READONLY") == "1"
    owned = [e for e in re.split("[,%s]" % re.escape(os.pathsep), os.environ.get("WORKBENCH_OWNED_FILES", ""))
             if e.strip()]
    cwd = data.get("cwd") or os.getcwd()
    root = os.environ.get("CLAUDE_PROJECT_DIR") or project_root(cwd)
    scope = os.path.join(root, *SCOPE_FILE.split("/"))
    has_file = os.path.lexists(scope)
    if not (readonly or owned or has_file):
        return None
    if readonly:
        return ("read-only mode (WORKBENCH_READONLY=1), so no file may be edited",
                "읽기 전용 모드(WORKBENCH_READONLY=1)라서 어떤 파일도 수정할 수 없습니다")
    try:
        allow, deny = scope_file_lists(scope) if has_file else (None, [])
        owned = patterns(owned) if owned else None
    except BadScope as error:
        return ("the edit scope is malformed (%s or WORKBENCH_OWNED_FILES): %s. All edits are denied until "
                "the user fixes it" % (SCOPE_FILE, error),
                "수정 범위 설정(%s 또는 WORKBENCH_OWNED_FILES)이 잘못되었습니다. 사용자가 고칠 때까지 모든 수정이 "
                "거부됩니다" % SCOPE_FILE)

    tool_input = data.get("tool_input") or {}
    path = tool_input.get("file_path") or tool_input.get("notebook_path")
    if not path:
        return ("the edit has no file path to check against the scope",
                "수정 범위와 비교할 파일 경로가 없습니다")
    target = os.path.realpath(os.path.join(cwd, path))
    real_scope = os.path.realpath(scope)
    fold, loose = os.name == "nt", os.name == "nt" or sys.platform == "darwin"
    norm = str.casefold if loose else str
    parent, name = os.path.split(norm(target))
    claude = os.path.basename(parent).casefold() == ".claude"
    if norm(target) == norm(real_scope) or (claude and name.casefold() == "edit-scope.json") or (
            os.path.exists(target) and os.path.exists(real_scope) and os.path.samefile(target, real_scope)):
        return ("%s defines the edit scope and cannot be edited while a scope is active" % SCOPE_FILE,
                "%s 는 수정 범위를 정하는 파일이라 범위가 켜진 동안에는 수정할 수 없습니다" % SCOPE_FILE)
    if claude and name.casefold().startswith("settings") and name.casefold().endswith(".json"):
        return ("Claude settings can turn hooks off, so they cannot be edited while a scope is active",
                "Claude 설정은 훅을 끌 수 있어서 범위가 켜진 동안에는 수정할 수 없습니다")
    pieces = target.replace("\\", "/").casefold().split("/")
    if pieces[-1] == ".claude.json" or (".claude", "hooks") in zip(pieces, pieces[1:-1]):
        return ("hooks and folder trust live there, so it cannot be edited while a scope is active",
                "훅과 폴더 신뢰 설정이 있는 곳이라 범위가 켜진 동안에는 수정할 수 없습니다")
    shown = " ".join(str(path).split())
    try:
        rel = os.path.relpath(os.path.normcase(target), os.path.normcase(os.path.realpath(root))).replace("\\", "/")
    except ValueError:  # another drive
        rel = ".."
    if rel == ".." or rel.startswith("../"):
        return ("%s resolves to a place outside the project folder" % shown,
                "%s 는 프로젝트 폴더 밖을 가리킵니다" % shown)
    if os.name == "nt" and any(":" in part or part != part.rstrip(". ") for part in rel.split("/")):
        return ("%s uses a stream name or a trailing dot or space, which Windows reads as another file" % shown,
                "%s 는 스트림 이름이나 끝의 점·공백이 있어 Windows에서 다른 파일로 해석될 수 있습니다" % shown)
    # folded everywhere: a case-insensitive mount (WSL, casefold ext4) does not show in os.name
    if matches(rel, deny, True, broad=True):
        return ("%s is in the \"deny\" list of %s" % (shown, SCOPE_FILE),
                "%s 는 %s 의 \"deny\" 목록에 있습니다" % (shown, SCOPE_FILE))
    for entries, source in ((owned, "WORKBENCH_OWNED_FILES"), (allow, SCOPE_FILE)):
        if entries is not None and not matches(rel, entries, fold):
            return ("%s is not among the files allowed by %s" % (shown, source),
                    "%s 는 %s 가 허용한 파일이 아닙니다" % (shown, source))
    return None


def main():
    if {"editguard", "all"} & set(os.environ.get("WORKBENCH_DISABLED_HOOKS", "").replace(",", " ").split()):
        return 0
    try:
        data = json.loads(sys.stdin.buffer.read())
        assert isinstance(data, dict)
    except Exception:
        data = {}  # an active scope still denies below
    try:
        why = check(data)
    except Exception:  # only reachable past the early return for "no scope": fail closed
        why = ("the path could not be checked against the edit scope", "경로를 수정 범위와 비교할 수 없습니다")
    if why:
        try:
            from workbench_lang import current
            korean = current() == "ko"
        except Exception:  # the deny must come out in any case
            korean = False
        text = ("Workbench edit guard: %s. 셸 명령으로 우회하지 말고, 범위가 잘못되었으면 사용자에게 알리세요." % why[1] if korean else
                "Workbench edit guard: %s. Do not work around it with a shell command; tell the user if the scope is wrong." % why[0])
        print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny", "permissionDecisionReason": text}}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
