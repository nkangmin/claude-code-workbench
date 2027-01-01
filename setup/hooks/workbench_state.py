#!/usr/bin/env python3
"""Shared per-session state of the hooks: where it lives, how a session is named, when it is deleted.

The folder also holds files that are settings, not session state (coach), so gc removes only the
names listed in OWNED. In the system temp folder it removes only the output logs of the trim hook.
"""
import contextlib
import json
import os
import re
import tempfile
import time

MAX_AGE = 14 * 86400
EVERY = 86400
STAMP = "gc-stamp"
# reads-*.json and its temporary file (read guard), context-* and rot-* (context hook)
OWNED = re.compile(r"reads-[\w-]*\.(?:json|tmp)|(?:context|rot)-[\w-]+|(?:orch|router|usage|brain|brainlog)-[\w-]+(?:\.json)?(?:\.lock)?|mode-plan\.json|tmp[a-z0-9_]{8}\.tmp")


TRIM_LOG = re.compile(r"workbench-(?:head|tail)?[0-9a-f]{16}\.log")  # workbench_trim_tests.log_path()


def state_key(session_id):
    """A session id as part of a file name: ASCII letters, digits and '-', at most 100; "" if none."""
    return re.sub(r"[^A-Za-z0-9-]", "", str(session_id or ""))[:100]


def state_dir():
    config = os.environ.get("CLAUDE_CONFIG_DIR") or os.path.join(os.path.expanduser("~"), ".claude")
    return os.environ.get("WORKBENCH_STATE_DIR") or os.path.join(config, "workbench-state")


def write_json_atomic(path, obj):
    """Write obj as JSON via a temp file in the same folder and os.replace. True if written, False on OSError."""
    tmp = None
    try:
        folder = os.path.dirname(path)
        os.makedirs(folder, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=folder, suffix=".tmp")
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(obj, f)
        for attempt in range(6):  # Windows: the target may be held open for a moment
            try:
                os.replace(tmp, path)
                break
            except OSError:
                if attempt == 5:
                    raise
                time.sleep(0.02 * (attempt + 1))
        return True
    except OSError:
        if tmp:
            try:
                os.remove(tmp)
            except OSError:
                pass
        return False


@contextlib.contextmanager
def locked(path, wait=1.0, stale=5.0):
    """Hold path + '.lock' (O_CREAT|O_EXCL) around a read-modify-write; a lock older than `stale` s is stolen.
    After `wait` s without the lock it goes on unlocked (never blocks a hook for long)."""
    lock = path + ".lock"
    held = False
    start = time.time()
    end = start + wait
    try:
        os.makedirs(os.path.dirname(lock), exist_ok=True)
    except OSError:
        pass
    while True:
        try:
            os.close(os.open(lock, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600))
            held = True
            break
        except FileExistsError:
            try:
                if time.time() - os.stat(lock).st_mtime > stale:
                    os.remove(lock)
                    continue
            except OSError:
                pass
            if time.time() >= end:
                break
            time.sleep(0.01)
        except PermissionError:  # Windows: a lock that is just being deleted cannot be opened; a folder without rights stays so
            if os.name != "nt" or time.time() >= min(end, start + 0.5):
                break
            time.sleep(0.01)
        except OSError:
            break
    try:
        yield held
    finally:
        for attempt in range(6 if held else 0):  # Windows: the lock may be held open for a moment
            try:
                os.remove(lock)
                break
            except FileNotFoundError:
                break
            except OSError:
                time.sleep(0.02 * (attempt + 1))


def remove_old(folder, names, now):
    """Delete regular files older than 14 days whose whole name matches; links are left alone."""
    with os.scandir(folder) as found:
        for entry in found:
            try:
                if (names.fullmatch(entry.name) and entry.is_file(follow_symlinks=False)
                        and now - entry.stat(follow_symlinks=False).st_mtime > MAX_AGE):
                    os.remove(entry.path)
            except OSError:
                pass


def gc(folder, now=None):
    """Delete this workbench's state files and trim logs older than 14 days, at most once a day. Never raises."""
    try:
        now = time.time() if now is None else now
        if os.path.islink(folder) or not os.path.isdir(folder):
            return
        stamp = os.path.join(folder, STAMP)
        try:
            # -60: a fresh stamp can look newer than `now` (coarse Windows clock)
            if -60 <= now - os.lstat(stamp).st_mtime < EVERY:
                return
            os.remove(stamp)  # recreated below; a link planted here is removed, not written through
        except FileNotFoundError:
            pass
        os.close(os.open(stamp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600))
        try:
            remove_old(folder, OWNED, now)
        finally:
            remove_old(tempfile.gettempdir(), TRIM_LOG, now)
    except Exception:
        pass
