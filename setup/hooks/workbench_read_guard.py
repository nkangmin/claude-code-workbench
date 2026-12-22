#!/usr/bin/env python3
"""PreToolUse(Read|Grep|Glob) hook: stop whole-file reads of large text files, cap Grep content output.

A large file read without offset or limit enters the context in full and is reread
on every later turn. This sends Claude back to search first and read a range. Passing
limit (or offset) reads anything on purpose, so nothing is blocked for good.
Generated files (minified, maps, lock files, dist/build output, node_modules) and logs get
a lower limit. A Grep in content mode without head_limit gets head_limit 100; any explicit
head_limit (0 = unlimited) is respected.

Claude Code already cuts Glob at 100 paths, so only one case is left: a match-all pattern in a
folder holding dependencies or build output, where those 100 paths are mostly noise. It is
refused with a hint; any narrower pattern or path passes.

Smaller text files that barely compress to anything new (highly repetitive) are refused whole too,
and so are opaque blobs: high byte entropy that hardly compresses (random, compressed or encrypted
bytes), or mostly unbroken ASCII runs (one-line base64, hex, minified data). Base64 or hex wrapped
into short lines only meets the size limit.
Reading the same unchanged range twice in one session is refused once, and so is a Read with an explicit limit
that lies inside a range read earlier; repeating the call passes. A refusal of a large file carries a short
index (symbols, headings or columns with line numbers) so the next call can be one ranged Read. The research
limit is 12 KB. A second registration of this hook for the same tool call gets the same answer.
"""
import hashlib
import json
import os
import re
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from workbench_math import SAMPLE, info_density, shannon_entropy  # noqa: E402
from workbench_session import active_mode  # noqa: E402
try:
    from workbench_index import build as build_index  # noqa: E402
except ImportError:  # an older install without the index module: the refusal just has no index
    def build_index(path, size, ext):
        return ""
from workbench_state import state_dir, state_key  # noqa: E402

LIMIT = 20000  # bytes; about 5,000 tokens
NOISY_LIMIT = 8000
RESEARCH_LIMIT = 12000  # research mode: raw text and dumps belong to a web-reader, not to this context
HUGE = 1_000_000
DENSE_LIMIT = 12000
DENSITY = 0.25
BLOB_ENTROPY = 5.8  # bits per byte; Korean prose can pass this, so density has to agree
BLOB_DENSITY = 0.85
# Printable ASCII only: Chinese or Japanese prose has long lines without spaces, and must not count.
RUN = re.compile(rb"[!-~]{200,}")
RUN_SHARE = 0.6
RENDERED = (b"\x89PNG", b"\xff\xd8\xff", b"GIF8", b"%PDF", b"BM")  # shown by Read whatever the name
SOURCE = {".py", ".js", ".ts", ".tsx", ".jsx", ".cs", ".go", ".rs", ".java", ".kt", ".c", ".h", ".cpp", ".rb",
          ".php", ".sql", ".md"}  # .sql is data in data mode
TRACKED = 200  # reads remembered per session
RANGES = 8  # read ranges remembered per file
PAGE = 2000  # lines Read returns when no limit is given
EDGE = 4096  # bytes hashed at each end of a file, for its stamp
REPEAT = ("Workbench read guard: already requested unchanged in this session; reuse that result. "
          "If it failed or is no longer in context, repeat the same Read and it will pass.")
SUBSUMED = ("Workbench read guard: these lines were already read unchanged in this session and lie inside that "
            "range; reuse it. If it is no longer in context, repeat the same Read and it will pass.")
NOISY = re.compile(r"(?:\.(?:log(?:\.\d+)?|jsonl|ndjson|csv|tsv|har|trace|lock|map)|\.(?:min|generated)\.\w+|\.g\.cs|\.designer\.cs|\.pb\.go"
                   r"|_pb2(?:_grpc)?\.py|package-lock\.json|pnpm-lock\.yaml|go\.sum)$", re.I)
DATA = re.compile(r"\.(?:csv|tsv|jsonl|ndjson|sql|har|trace|json)$", re.I)
PROFILED = re.compile(r"\.(?:csv|tsv|jsonl|ndjson|json)$", re.I)
NOISY_DIRS = {"node_modules", "dist", "build", ".next"}
GREP_LINES = 100
CATCH_ALL = re.compile(r"(?:\*\*/)*\*{1,2}(?:/\*)?(?:\.\*)?")  # *, **, **/*, **/*.*
HEAVY = NOISY_DIRS | {".venv", "venv", "target", "__pycache__"}
SKIP = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp", ".pdf", ".ipynb", ".svg"}


def is_noisy(path, cwd=None):
    """A log, or a file a tool wrote. Folder names count only below the project folder."""
    path, cwd = path.replace("\\", "/"), (cwd or "").replace("\\", "/").rstrip("/")
    if cwd and path.startswith(cwd + "/"):
        path = path[len(cwd) + 1:]
    return bool(NOISY.search(path)) or bool(NOISY_DIRS & set(path.split("/")[:-1]))


def repetitive(path, data_mode):
    """True for a text file, not source code, that is mostly the same content over and over."""
    ext = os.path.splitext(path)[1].lower()
    if ext in SOURCE and not (data_mode and ext == ".sql"):
        return False
    try:
        with open(path, "rb") as f:
            sample = f.read(SAMPLE)
    except OSError:
        return False
    return b"\0" not in sample and info_density(sample) < DENSITY


def blob_sample(path, data_mode):
    """The first bytes of a file that is not source code or an image or PDF, else b""."""
    ext = os.path.splitext(path)[1].lower()
    if ext in SOURCE and not (data_mode and ext == ".sql"):
        return b""
    try:
        with open(path, "rb") as f:
            sample = f.read(SAMPLE)
    except OSError:
        return b""
    if sample.startswith(RENDERED) or (sample[:4] == b"RIFF" and sample[8:12] == b"WEBP"):
        return b""
    return sample


def opaque(path, data_mode):
    """True if the bytes look random."""
    sample = blob_sample(path, data_mode)
    return shannon_entropy(sample) > BLOB_ENTROPY and info_density(sample) > BLOB_DENSITY


def unbroken(path, data_mode):
    """True if most of the file is long ASCII runs without a space or newline."""
    sample = blob_sample(path, data_mode)
    return bool(sample) and sum(len(m) for m in RUN.findall(sample)) >= RUN_SHARE * len(sample)


def reason(tool_input, cwd=None):
    """Why this read should be narrowed, or None to let it through."""
    path = tool_input.get("file_path") or ""
    if any(tool_input.get(k) is not None for k in ("offset", "limit", "pages")) or tool_input.get("allow_large"):
        return None
    if os.path.splitext(path)[1].lower() in SKIP:
        return None
    if not os.path.isfile(path):
        return None  # missing, a folder or a device: let Read handle it
    try:
        size = os.path.getsize(path)
    except OSError:
        return None  # missing or unreadable: let Read report it
    mode = active_mode()
    data_mode = mode == "data"
    limit, noisy_limit = (RESEARCH_LIMIT, NOISY_LIMIT) if mode == "research" else (LIMIT, NOISY_LIMIT)
    data = data_mode and bool(DATA.search(path))
    noisy = is_noisy(path, cwd) or data
    profile = "Data mode: profile it with data_profile.py (columns, counts, samples) instead of reading it"
    if size > DENSE_LIMIT and opaque(path, data_mode):
        return ("Workbench read guard: %s is %d KB of opaque data (encoded, compressed or encrypted). Grep it for "
                "the text you need, or Read a range with offset and limit. To read it whole on purpose, pass "
                "limit." % (path, size // 1000))
    if size <= (noisy_limit if noisy else limit):
        if size > DENSE_LIMIT and unbroken(path, data_mode):
            return ("Workbench read guard: %s is %d KB of long unbroken strings (base64, hex or minified data). "
                    "Grep it for the text you need, or Read a range with offset and limit. To read it whole on "
                    "purpose, pass limit." % (path, size // 1000))
        if size <= DENSE_LIMIT or not repetitive(path, data_mode):
            return None
        return ("Workbench read guard: %s is %d KB of highly repetitive text. %s, or Read a range with offset "
                "and limit. To read it whole on purpose, pass limit." % (
                    path, size // 1000,
                    profile if data and PROFILED.search(path) else "Grep it for the text you need first"))
    lines, seen = 0, 0
    with open(path, "rb") as f:
        while seen < 8_000_000:  # enough to describe it; never scan a huge file whole
            chunk = f.read(1 << 20)
            if not chunk:
                break
            lines, seen = lines + chunk.count(b"\n"), seen + len(chunk)
    count = "%d lines" % lines if seen >= size else "over %d lines" % lines
    hint = ("It is a log or generated file: profile or grep first (Grep it for the error or name you need)" if noisy
            else "Grep it for the symbol or text you need (-n gives line numbers)")
    tail = ("It is very large: never read it whole, or let a subagent search it and report back."
            if size > HUGE else "To read it whole on purpose, pass limit.")
    if data and PROFILED.search(path):
        hint = profile
    if mode == "research":
        hint += "; for web or source extraction let a web-reader subagent read it and return cited facts"
    index = build_index(path, size, os.path.splitext(path)[1].lower())
    return "Workbench read guard: %s is %d KB (%s). %s, then Read with offset and limit. %s%s" % (
        path, size // 1000, count, hint, tail, " Index: %s" % index if index else "")


def span(tool_input):
    """First and last line a Read returns."""
    start = max(1, int(tool_input.get("offset") or 1))
    limit = tool_input.get("limit")
    return start, start + (int(limit) if limit else PAGE) - 1


def edge_hash(path, size):
    """Hash of the first and last EDGE bytes: a same-size edit that kept the mtime still shows there."""
    with open(path, "rb") as f:
        head = f.read(EDGE)
        f.seek(max(0, size - EDGE))
        return hashlib.sha256(head + f.read(EDGE)).hexdigest()[:16]


def repeat_read(data):
    """True if this exact read of an unchanged file was already let through; it then passes next time.

    "sub" if only a range inside an earlier read of the unchanged file is asked again; that is refused once too.
    A second registration of this hook (same tool_use_id) gets the same answer, not a second turn of the toggle.
    """
    session = state_key(data.get("session_id"))
    tool_input = data["tool_input"]
    path = tool_input.get("file_path")
    if not session or not path:
        return False
    path = os.path.normcase(os.path.realpath(os.path.join(data.get("cwd") or ".", path)))
    if not os.path.isfile(path):
        return False
    info = os.stat(path)
    key = hashlib.sha256(json.dumps([data.get("agent_id"), data.get("transcript_path"), path] + [
        tool_input.get(k) for k in ("offset", "limit", "pages")]).encode("utf-8")).hexdigest()
    where = "rng:" + hashlib.sha256(json.dumps([data.get("agent_id"), data.get("transcript_path"), path]).encode("utf-8")).hexdigest()
    try:
        stamp = "%d:%d:%s" % (info.st_mtime_ns, info.st_size, edge_hash(path, info.st_size))
    except OSError:
        return False  # unreadable: let Read report it
    folder = state_dir()
    state = os.path.join(folder, "reads-%s.json" % session)
    try:
        with open(state, encoding="utf-8") as f:
            seen = json.load(f)
        assert isinstance(seen, dict)
    except (OSError, ValueError, AssertionError):
        seen = {}
    call = "id:%s" % re.sub(r"[^\w-]", "", str(data.get("tool_use_id") or ""))[:60] if data.get("tool_use_id") else ""
    if call and call in seen:
        return {"1": True, "s": "sub"}.get(seen[call], False)
    verdict = False
    ranged = tool_input.get("pages") is None and bool(tool_input.get("limit"))  # only explicit ranges are compared
    start, end = span(tool_input) if ranged else (0, 0)
    ranges = [r for r in seen.get(where, []) if isinstance(r, list) and len(r) == 3 and r[0] == stamp] if ranged else []
    if seen.pop(key, None) == stamp:
        verdict = True  # dropped on a repeat, so the next call passes and re-arms
    elif ranged and any(r[1] <= start and end <= r[2] for r in ranges):
        if seen.pop("sub:" + key, None) != stamp:
            seen["sub:" + key] = stamp
            verdict = "sub"
    if not verdict:
        seen[key] = stamp
        if ranged:
            seen[where] = (ranges + [[stamp, start, end]])[-RANGES:]
    if call:
        seen[call] = {True: "1", "sub": "s"}.get(verdict, "0")
    for old in list(seen)[:-TRACKED]:
        del seen[old]
    os.makedirs(folder, mode=0o700, exist_ok=True)
    handle, temp = tempfile.mkstemp(dir=folder, prefix="reads-", suffix=".tmp")  # created 0600
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as f:
            json.dump(seen, f)
        os.replace(temp, state)  # a failure here raises: never deny what could not be remembered
    finally:
        if os.path.exists(temp):
            os.remove(temp)
    return verdict


def capped_grep(tool_input):
    """The Grep input with a line cap, or None to leave it alone."""
    if tool_input.get("output_mode") != "content" or tool_input.get("head_limit") is not None:
        return None
    return dict(tool_input, head_limit=GREP_LINES)


def broad_glob(tool_input, cwd=None):
    """Why this Glob should be narrowed, or None to let it through."""
    if not CATCH_ALL.fullmatch(tool_input.get("pattern") or ""):
        return None
    root = os.path.join(cwd or ".", tool_input.get("path") or "")
    heavy = sorted(d for d in HEAVY if os.path.isdir(os.path.join(root, d)))
    if not heavy:
        return None
    return ("Workbench read guard: this pattern also lists %s, and Glob shows only 100 paths. "
            "Use a narrower pattern or path, such as src/**/* or **/*.py." % ", ".join(heavy))


def main():
    if {"read", "all"} & set(os.environ.get("WORKBENCH_DISABLED_HOOKS", "").replace(",", " ").split()):
        return 0
    try:
        data = json.loads(sys.stdin.buffer.read())
        tool_input = data["tool_input"]
        grep = data.get("tool_name") == "Grep"
        check = broad_glob if data.get("tool_name") == "Glob" else reason
        why = None if grep else check(tool_input, data.get("cwd"))
        capped = capped_grep(tool_input) if grep else None
    except Exception:
        return 0
    if data.get("tool_name") == "Read" and not why:
        try:
            verdict = repeat_read(data)
            why = SUBSUMED if verdict == "sub" else REPEAT if verdict else None
        except Exception:
            why = None
    if capped:
        print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "updatedInput": capped}}))
    if why:
        print(json.dumps({"hookSpecificOutput": {
            "hookEventName": "PreToolUse", "permissionDecision": "deny", "permissionDecisionReason": why}}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
