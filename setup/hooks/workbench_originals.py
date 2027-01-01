#!/usr/bin/env python3
"""Keeps the user's original data files as they were. One file, four hook events and a small command line.

Active in the data, document, research and design modes, and in Default once the router saw that kind of work.
The coding mode protects only what .claude/originals.json lists. What counts as an original: a data, office, PDF
(design: also image and layout) file, or anything in a raw/ or 원본/ folder, that was there before this session's
first look. Files made in this session, files in output-like folders and names such as *_clean.csv are free.
  UserPromptSubmit   the user's own words ("원본 덮어써", "overwrite the original", or a yes after a deny) lift it, one turn
  PreToolUse edit    an edit or overwrite of an original is denied: write a copy to output/
  PreToolUse Bash    the same for redirects, sed -i, mv, rm, cp onto it, tee, truncate, sort -o, sqlite3 writes, inline Python;
                     before any command that may write, small originals are copied to the workbench state folder
  PostToolUse Bash   sizes and times are compared, so a script that changed an original is reported at once
  python3 workbench_originals.py status              what is protected, changed or missing (reads no contents)
  python3 workbench_originals.py restore FILE        put the copy back; the changed version is kept next to the copy
.claude/originals.json: {"protect": [globs], "ignore": [globs]}. Any error allows the command.
Turn off with WORKBENCH_DISABLED_HOOKS=originals.
"""
import fnmatch
import glob
import hashlib
import json
import os
import re
import shlex
import shutil
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

DATA = frozenset("csv tsv xlsx xls xlsm xlsb ods parquet feather avro orc sqlite sqlite3 db sav dta rds jsonl ndjson "
                 "docx doc pptx ppt pdf hwp hwpx key pages numbers odt odp rtf epub".split())
ART = frozenset("psd ai sketch fig xd indd eps afdesign png jpg jpeg webp tif tiff heic raw mp4 mov".split())
FREE_DIRS = frozenset("output outputs out result results work tmp temp dist build processed clean cleaned export exports draft drafts "
                      "결과 결과물 산출물 출력 정리본 사본 작업".split())
RAW_DIRS = frozenset("raw original originals 원본 원자료".split())
SKIP_DIRS = frozenset("node_modules __pycache__ venv site-packages library".split())
FREE_NAME = re.compile(r"(?:[_\-. ](?:clean(?:ed)?|out(?:put)?|results?|copy|draft|new|v\d+)|정리본?|결과|사본|복사본)$", re.I)
MAX_DEPTH, MAX_FILES, MAX_SECONDS = 4, 2000, 1.5
COPY_EACH, COPY_ALL = 20 * 2 ** 20, 50 * 2 ** 20
KEEP = 14 * 86400
LIFT = re.compile(r"원본(?:\s*파일)?(?:을|에|에다|까지|도)?\s*(?:직접|바로|그대로)?\s*(?:수정해|고쳐|덮어\s*써|덮어\s*쓰|바꿔|삭제해|지워|옮겨)"
                  r"|덮어\s*써\s*(?:줘|도\s*(?:돼|됩|좋))|\b(?:overwrite|edit|change|modify|replace|delete)\s+(?:the\s+|my\s+)?originals?\b"
                  r"|\b(?:edit|modify|overwrite)\b.{0,30}\bin\s+place\b", re.I)
NOT_LIFT = re.compile(r"말고|마라|말아|하지\s*마|지\s*(?:말|마|않)|안\s*(?:돼|되)|없이|금지|\b(?:don'?t|do\s+not|never|without|not|no)\b|[?？]\s*$", re.I)
READ_ONLY = re.compile(r"^\s*(?:(?:ls|cat|head|tail|wc|file|stat|du|df|pwd|echo|grep|rg|find|which|date|git\s+(?:status|log|diff|show)|"
                       r"cut|sort|uniq|column|sqlite3\s+-readonly)\b[^;&|<>`$]*(?:\||$))+\s*$")
SQL_WRITE = re.compile(r"(?i)\b(?:insert|update|delete|drop|alter|create|replace|vacuum|reindex)\b|^\s*\.(?:import|restore)\b")
INLINE = re.compile(r"""(?:\.(?:to_csv|to_excel|to_parquet|to_feather|to_json|to_sql|write_text|write_bytes|write_csv|write_parquet|write_excel|save|savefig|dump)\s*\(\s*(?:f|r)?|"""
                    r"""\bExcelWriter\s*\(\s*|\b(?:os\.(?:remove|unlink|truncate)|shutil\.move)\s*\(\s*)(['"])(?P<a>[^'"\n]+)\1"""
                    r"""|\bopen\s*\(\s*(['"])(?P<b>[^'"\n]+)\3\s*,\s*(?:mode\s*=\s*)?['"][^'"]*[wax+][^'"]*['"]"""
                    r"""|\bPath\s*\(\s*(['"])(?P<c>[^'"\n]+)\5\s*\)\s*\.(?:write_text|write_bytes|unlink|rename|replace)\b"""
                    r"""|\bshutil\.copy\w*\s*\([^,\n]+,\s*(['"])(?P<d>[^'"\n]+)\7""")
TAKE_ALL = frozenset("rm unlink shred truncate mv mogrify dos2unix unix2dos gzip bzip2 xz gunzip bunzip2 unxz rename "
                     "remove-item set-content clear-content move-item rename-item".split())
DENY = ("Workbench originals guard: %s is an original (it was there before this session). Write the result to output/%s and leave "
        "the source as it is. Only if the user wants the original itself changed: ask them once, in plain words, and wait.")


def off():
    return bool({"originals", "all"} & set(os.environ.get("WORKBENCH_DISABLED_HOOKS", "").replace(",", " ").split()))


def load(path):
    try:
        with open(path, encoding="utf-8") as f:
            state = json.load(f)
        return state if isinstance(state, dict) else {}
    except (OSError, ValueError):
        return {}


def place(data):
    """(state file, project root, cwd) for this session, or None without a session id."""
    from workbench_state import state_dir, state_key
    key = state_key(data.get("session_id"))
    cwd = data.get("cwd") or os.getcwd()
    root = os.path.realpath(os.environ.get("CLAUDE_PROJECT_DIR") or cwd)
    return (os.path.join(state_dir(), "originals-%s.json" % key), root, os.path.realpath(cwd)) if key else None


def rules(root):
    config = load(os.path.join(root, ".claude", "originals.json"))
    return {k: [str(p) for p in config.get(k, []) if isinstance(p, str)] if isinstance(config.get(k), list) else []
            for k in ("protect", "ignore")}


def active(data, root):
    """(protected suffixes, glob lists) or None when nothing is protected in this session."""
    from workbench_session import active_mode
    mode, listed = active_mode(), rules(root)
    if mode == "default":
        from workbench_state import state_dir, state_key
        mode = load(os.path.join(state_dir(), "router-%s.json" % state_key(data.get("session_id")))).get("domain")
    if mode in ("data", "document", "research"):
        return DATA, listed
    if mode == "design":
        return DATA | ART, listed
    return (frozenset(), listed) if listed["protect"] else None


def protectable(rel, suffixes, listed):
    rel = rel.replace("\\", "/")
    parts = rel.split("/")
    hit = lambda globs: any(fnmatch.fnmatch(rel, g) or fnmatch.fnmatch(parts[-1], g) or rel.startswith(g.rstrip("/") + "/") for g in globs)
    if hit(listed["protect"]):
        return True
    folders = {p.lower() for p in parts[:-1]}
    stem, _, ext = parts[-1].rpartition(".")
    if hit(listed["ignore"]) or folders & FREE_DIRS or parts[-1].startswith((".", "~$")):
        return False
    return bool(stem) and ((ext.lower() in suffixes and not FREE_NAME.search(stem)) or (bool(suffixes) and bool(folders & RAW_DIRS)))


def signature(path):
    st = os.stat(path)
    return [st.st_size, st.st_mtime_ns]


def scan(root, suffixes, listed):
    """{relative path: [size, mtime]} of the originals under root; names and sizes only, bounded in depth, count and time."""
    found, end = {}, time.time() + MAX_SECONDS
    if root in (os.path.realpath(os.path.expanduser("~")), os.path.dirname(root)):
        return found  # a home folder or a drive root is not a project; named files are still checked
    stack = [(root, 0)]
    while stack and len(found) < MAX_FILES and time.time() < end:
        folder, depth = stack.pop()
        try:
            entries = list(os.scandir(folder))
        except OSError:
            continue
        for entry in entries:
            try:
                if entry.is_dir(follow_symlinks=False):
                    if depth < MAX_DEPTH and not entry.name.startswith(".") and entry.name.lower() not in SKIP_DIRS:
                        stack.append((entry.path, depth + 1))
                    continue
                rel = os.path.relpath(entry.path, root).replace("\\", "/")
                if entry.is_file() and protectable(rel, suffixes, listed):
                    found[rel] = signature(entry.path)
            except OSError:
                continue
            if len(found) >= MAX_FILES:
                break
    return found


def session(data, where, kind):
    """This session's state with its baseline; taken once, and again when other suffixes become protected."""
    from workbench_state import write_json_atomic
    path, root, _ = where
    state, want = load(path), sorted(kind[0])
    if state.get("root") != root or state.get("suffixes") != want:
        old = state.get("files") if state.get("root") == root and isinstance(state.get("files"), dict) else {}
        made = set(state.get("made", [])) if state.get("root") == root else set()
        files = {k: v for k, v in scan(root, *kind).items() if k not in made}
        files.update(old)
        state.update(root=root, suffixes=want, files=files, since=state.get("since") or time.time(), copies=state.get("copies") or {})
        write_json_atomic(path, state)
        drop_old(os.path.dirname(path))
    return state


def drop_old(folder):
    """Remove this hook's own copy folders and state files after 14 days."""
    try:
        for entry in list(os.scandir(folder)):
            if re.fullmatch(r"originals-[\w-]+(?:\.json|\.d)", entry.name) and not entry.is_symlink() \
                    and time.time() - entry.stat().st_mtime > KEEP:
                shutil.rmtree(entry.path, ignore_errors=True) if entry.is_dir() else os.remove(entry.path)
    except OSError:
        pass


def original(path, state, kind, cwd):
    """Relative (or full) name when path is a protected original that exists, else ""."""
    if not path or path.startswith("-") or path.startswith("/dev/"):
        return ""
    full = os.path.realpath(os.path.join(cwd, os.path.expanduser(path)))
    if not os.path.isfile(full):
        return ""
    rel = os.path.relpath(full, state["root"]).replace("\\", "/")
    if not rel.startswith("../"):
        return rel if rel in state["files"] else ""
    try:  # outside the project: older than the session's first look
        return full if protectable("/".join(full.split(os.sep)[-3:]), *kind) and os.stat(full).st_mtime < state["since"] else ""
    except OSError:
        return ""


def words_of(segment):
    try:
        lexer = shlex.shlex(segment, posix=True, punctuation_chars=";&|<>()")
        lexer.whitespace_split, lexer.commenters = True, ""
        return list(lexer)
    except ValueError:
        return segment.split()


def written(command, cwd):
    """(folder, path) pairs that this shell command would write, move or delete, as far as the text shows it."""
    out, inline = [], command
    heredoc = re.compile(r"<<-?\s*(['\"]?)(\w+)\1.*?\n.*?^\s*\2\s*$", re.S | re.M)
    for m in INLINE.finditer(inline):
        out.append((cwd, next(g for g in (m.group("a"), m.group("b"), m.group("c"), m.group("d")) if g)))
    folder, words = cwd, []
    flat = re.sub(r"\\\n", " ", heredoc.sub("\n", command)).replace("\n", " ; ")

    def finish():
        nonlocal folder
        plain, k = [], 0
        while k < len(words):
            if re.fullmatch(r"[<>&|]*>[<>&|]*", words[k]):
                target = words[k + 1] if k + 1 < len(words) else ""
                if not target.isdigit():
                    out.append((folder, target))
                if plain and plain[-1].isdigit():
                    plain.pop()
                k += 2
                continue
            plain.append(words[k])
            k += 1
        while plain and (re.match(r"^\w+=", plain[0]) or plain[0] in ("sudo", "command", "env", "time", "nohup", "then", "do", "else", "{")):
            plain.pop(0)
        if not plain:
            return
        name, args = os.path.basename(plain[0]).lower(), plain[1:]
        named = [a for a in args if not a.startswith("-")]
        if name == "cd":
            folder = os.path.realpath(os.path.join(folder, os.path.expanduser(named[0]))) if named else folder
        elif name in TAKE_ALL and not (name in ("gzip", "bzip2", "xz", "gunzip", "bunzip2", "unxz") and {"-k", "-c", "--keep", "--stdout", "-l", "-t"} & set(args)):
            out.extend((folder, a) for a in named)
            if name == "mv" and len(named) > 1:
                out.extend((folder, os.path.join(named[-1], os.path.basename(a))) for a in named[:-1])
        elif name in ("cp", "rsync", "install", "ditto", "ln", "copy-item") and len(named) > 1:
            if name != "cp" or "-n" not in args:
                out.append((folder, named[-1]))
                out.extend((folder, os.path.join(named[-1], os.path.basename(a))) for a in named[:-1])
        elif name in ("sed", "gsed", "perl", "ruby") and any(re.match(r"-[a-zA-Z]*i|--in-place", a) for a in args):
            out.extend((folder, a) for a in named)
        elif name in ("tee", "out-file"):
            out.extend((folder, a) for a in named)
        elif name == "dd":
            out.extend((folder, a[3:]) for a in args if a.startswith("of="))
        elif name in ("sqlite3", "duckdb") and named and SQL_WRITE.search(" ".join(named[1:]) or command) and "-readonly" not in args:
            out.append((folder, named[0]))
        for k, a in enumerate(args[:-1]):
            if a in ("-o", "--output") and name in ("sort", "iconv", "curl", "qpdf", "pandoc", "jq", "mlr", "xsv", "csvcut", "gs"):
                out.append((folder, args[k + 1]))
        if "--replace-input" in args or "-overwrite_original" in args:
            out.extend((folder, a) for a in named)

    for word in words_of(flat) + [";"]:
        if re.fullmatch(r"[;&|()]+", word) and not re.fullmatch(r"&>+|>+[&|]?", word):
            finish()
            words = []
        else:
            words.append(word)
    return out


def hit(command, state, kind, cwd):
    """The first original that the command would touch, or ""."""
    for folder, path in written(command, cwd):
        names = [path]
        if re.search(r"[*?\[]", path):
            names = glob.glob(os.path.join(folder, os.path.expanduser(path)))[:200]
        for name in names:
            found = original(name, state, kind, folder)
            if found:
                return found
            full = os.path.realpath(os.path.join(folder, os.path.expanduser(name)))
            if os.path.isdir(full) and re.search(r"\b(?:rm|mv)\b", command):  # a folder that holds originals
                rel = os.path.relpath(full, state["root"]).replace("\\", "/")
                inside = next((f for f in state["files"] if (rel == "." or f.startswith(rel + "/"))
                               and os.path.exists(os.path.join(state["root"], f))), "")
                target = folder == full or path.rstrip("/") in command.split()[-1:]
                if inside and not (target and not re.search(r"\brm\b", command)):
                    return inside
    return ""


def keep_copies(path, state):
    """Copy originals that fit the budget next to the state file, once per version. Cloud-only files are not downloaded."""
    from workbench_state import write_json_atomic
    folder, copies = path[:-5] + ".d", state["copies"]
    used, changed = sum(c[1] for c in copies.values()), False
    for rel, sig in state["files"].items():
        if rel in copies or sig[0] > COPY_EACH or used + sig[0] > COPY_ALL:
            continue
        src = os.path.join(state["root"], rel)
        try:
            st = os.stat(src)
            if [st.st_size, st.st_mtime_ns] != sig or (st.st_size and getattr(st, "st_blocks", 1) == 0):
                continue
            os.makedirs(folder, mode=0o700, exist_ok=True)
            name = hashlib.sha256(rel.encode("utf-8")).hexdigest()[:16] + os.path.splitext(rel)[1]
            target = os.path.join(folder, name)
            shutil.copyfile(src, target)
            os.chmod(target, 0o600)
            os.utime(target, ns=(st.st_atime_ns, st.st_mtime_ns))
        except OSError:
            continue
        copies[rel], used, changed = [name, sig[0]], used + sig[0], True
    if changed:
        write_json_atomic(path, state)


def damage(state):
    """{relative path: "changed" or "missing"} against the baseline."""
    out = {}
    for rel, sig in state.get("files", {}).items():
        try:
            if signature(os.path.join(state["root"], rel)) != sig:
                out[rel] = "changed"
        except FileNotFoundError:
            out[rel] = "missing"
        except OSError:
            pass
    return out


def on_prompt(data, where):
    """The user's words open the originals for this turn only."""
    from workbench_state import locked, state_dir, state_key, write_json_atomic
    path, prompt = where[0], str(data.get("prompt") or "")[:4000]
    lift = bool(LIFT.search(prompt)) and not NOT_LIFT.search(prompt)
    if not lift and not os.path.isfile(path):
        return
    with locked(path):
        state = load(path)
        if state.get("asked") and not lift:
            from workbench_router import NO, is_yes
            key = state_key(data.get("session_id"))
            other = load(os.path.join(state_dir(), "router-%s.json" % key)).get("pending_mode") or \
                load(os.path.join(state_dir(), "orch-%s.json" % key)).get("pending")
            lift = is_yes(prompt) and not NO.search(prompt) and not other  # one yes answers one question
        state.update(open=lift, asked=False)
        write_json_atomic(path, state)


def on_tool(data, where):
    """The deny or the report for one tool event, as hook output; None for silence."""
    from workbench_state import locked, write_json_atomic
    path, root, cwd = where
    kind = active(data, root)
    if not kind:
        return None
    tool, given = data.get("tool_name"), data.get("tool_input") or {}
    after = data.get("hook_event_name") == "PostToolUse"
    with locked(path):
        state = session(data, where, kind)
        if after:
            bad = {k: v for k, v in damage(state).items() if state.get("told", {}).get(k) != v}
            if not bad:
                return None
            if state.get("open"):  # the user asked for it: this is the new baseline
                for rel in bad:
                    try:
                        state["files"][rel] = signature(os.path.join(root, rel))
                        state["copies"].pop(rel, None)
                    except OSError:
                        state["files"].pop(rel, None)
                write_json_atomic(path, state)
                return None
            state.setdefault("told", {}).update(bad)
            write_json_atomic(path, state)
            shown = ", ".join("%s (%s%s)" % (rel, how, "" if rel in state["copies"] else ", no copy") for rel, how in sorted(bad.items())[:5])
            here = os.path.abspath(__file__).replace("\\", "/")
            return {"hookSpecificOutput": {"hookEventName": "PostToolUse", "additionalContext":
                    "Workbench originals guard: the last command altered %d original file(s): %s. Stop and tell the user now. Put each back with "
                    "`python3 %s restore FILE`, then make the script write to output/. If the user edited the file themselves, say so and go on."
                    % (len(bad), shown, shlex.quote(here))}}
        if tool in ("Bash", "PowerShell"):
            command = str(given.get("command") or "")
            found = "" if state.get("open") else hit(command, state, kind, cwd)
            if not found and not READ_ONLY.match(command):
                keep_copies(path, state)
        else:
            target = str(given.get("file_path") or given.get("notebook_path") or "")
            found = "" if state.get("open") else original(target, state, kind, cwd)
            if not found and target.replace("\\", "/").endswith(".claude/originals.json") and not state.get("open"):
                found = ".claude/originals.json"
            if not found and target:  # a new file is not an original, also not after a rescan
                rel = os.path.relpath(os.path.realpath(os.path.join(cwd, target)), root).replace("\\", "/")
                if rel not in state["files"] and rel not in state.get("made", []) and protectable(rel, *kind):
                    state["made"] = (state.get("made", []) + [rel])[-500:]
                    write_json_atomic(path, state)
        if not found:
            return None
        state["asked"] = True
        write_json_atomic(path, state)
    return {"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                   "permissionDecisionReason": DENY % (found, os.path.basename(found))}}


def main():
    if off():
        return 0
    try:
        data = json.loads(sys.stdin.buffer.read())
        where = place(data)
        answer = None
        if where and "prompt" in data:
            on_prompt(data, where)
        elif where:
            answer = on_tool(data, where)
    except Exception:
        return 0  # fail open
    if answer:
        print(json.dumps(answer))
    return 0


def states_here(root):
    from workbench_state import state_dir
    found = []
    for path in glob.glob(os.path.join(glob.escape(state_dir()), "originals-*.json")):
        state = load(path)
        if state.get("root") == root and isinstance(state.get("files"), dict):
            found.append((os.path.getmtime(path), path, state))
    return sorted(found, key=lambda item: item[0], reverse=True)


def cli(argv):
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    here = os.path.realpath(os.environ.get("CLAUDE_PROJECT_DIR") or os.getcwd())
    found = states_here(here)
    if not found:
        print("No baseline for %s yet: the guard takes one on the first tool call in a data, document, research or design mode." % here)
        return 1
    if argv[0] == "status":
        _, _, state = found[0]
        bad = damage(state)
        print("%d original(s), %d with a copy, %d changed or missing (compared by size and time)"
              % (len(state["files"]), len(state.get("copies", {})), len(bad)))
        for rel, how in sorted(bad.items()):
            print("%s: %s%s" % (how, rel, "" if rel in state.get("copies", {}) else " (no copy)"))
        return 1 if bad else 0
    full = os.path.realpath(argv[1])
    rel = os.path.relpath(full, here).replace("\\", "/")
    for _, path, state in found:
        if rel in state.get("copies", {}):
            folder = path[:-5] + ".d"
            source = os.path.join(folder, state["copies"][rel][0])
            if not os.path.isfile(source):
                continue
            kept = ""
            if os.path.lexists(full):
                kept = os.path.join(folder, "changed-%d-%s" % (time.time(), os.path.basename(full)))
                shutil.copyfile(full, kept)
            os.makedirs(os.path.dirname(full), exist_ok=True)
            shutil.copyfile(source, full)
            size, when = state["files"][rel]
            os.utime(full, ns=(when, when))
            state.get("told", {}).pop(rel, None)
            from workbench_state import write_json_atomic
            write_json_atomic(path, state)
            print("restored %s (%d bytes)%s" % (rel, size, "; the changed version is in " + kept if kept else ""))
            return 0
    print("no copy of %s was kept (too large, cloud-only, or not an original)" % rel)
    return 1


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] in ("status", "restore") and len(sys.argv) >= (3 if sys.argv[1] == "restore" else 2):
        sys.exit(cli(sys.argv[1:]))
    sys.exit(main())
