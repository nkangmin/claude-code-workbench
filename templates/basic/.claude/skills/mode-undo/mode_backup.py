#!/usr/bin/env python3
"""Backup, undo and reset engine for the work modes (/coding, /document, /research, /data, default).

  status                 mode, current backup, how many older switches remain
  skills                 local skills (on and off) with their descriptions
  push --mode NAME       record a switch before changing anything (backup JSON on stdin or --file)
  apply-moves            move skills and agents as the current backup says
  revert-moves           move them back (undo)
  pop | skip             retire the current backup / set a broken one aside
  reset-plan             what the recorded switches changed, against the baseline, plus orphans and conflicts
  clear-cache            remove the research cache (only when the user asks)
  set-mode TEXT | clear-mode
  reset-to-default [--dry-run]   reset-exec, then mode `default`; on failure the mode is left as it was
  cache-get KEY | cache-put KEY   research results, kept for 7 days (items as JSON on stdin or --file)
One-call batch commands (a plan is JSON; plugin calls always use --scope user and never uninstall):
  plan-mode MODE [--lang ko|en] [--project-dir D] [--file EXTRA] [--out FILE | --save-plan]   scan local skills, agents and plugins -> one plan
  apply-plan [--plan FILE|stdin] [--dry-run]    push the backup, move everything, toggle plugins, verify, set the mode
  undo-plan [--dry-run]                         the full reverse of the current backup, then pop it
  reset-exec [--include-orphans] [--clear-cache] [--dry-run]   back to the baseline (the backup is kept for /mode-undo)
  render-cards [--plan FILE|stdin | --from-plan MODE] [--lang L] [--html [OUT]] [--open]   cards via catalog_render.py
  live-cards [--lang ko|en] [--html [OUT]] [--open]   cards of the real on/off state (read-only; works from any folder)
Env WORKBENCH_CLAUDE_BIN overrides the claude executable (a path or a JSON argv list).

Files under --claude-dir (default ~/.claude): mode, mode-backup.json, mode-backup.history/, skills-off/,
agents-off/, mode-research-cache.json. Nothing is deleted or overwritten in the backup chain or the item folders.
Agent moves (agents/x.md <-> agents-off/x.md) are recorded as skillMoves entries named x.md.
--dry-run writes nothing. Output is one JSON value; exit 1 = something failed, 2 = bad input.
"""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

TTL = 7 * 24 * 3600
# never moved by a mode switch; skills the installer added are protected too
PROTECTED = {"coding", "document", "research", "data", "mode-undo", "mode-reset", "handoff", "find-skills",
             "team", "kit-init", "orchestrate", "safe-ask", "start", "fix", "check", "idea", "hf-models",
             "기본", "mode-default", "코딩", "문서", "데이터", "리서치", "mode-pick"}
# agents that are never turned off
PROTECTED_AGENTS = {"scout", "web-reader", "reviewer", "chief-orchestrator", "guide"}
FOLDERS = (("skills", "skills-off"), ("agents", "agents-off"))
KEYS = {"plugins": ("id", "enabledBefore"), "connectors": ("name", "enabledBefore"), "skillMoves": ("name", "from", "to")}


class Bad(Exception):
    pass


class Store:
    def __init__(self, root, dry):
        self.root, self.dry = Path(root).expanduser().resolve(), dry
        self.current = self.root / "mode-backup.json"
        self.history = self.root / "mode-backup.history"
        self.undone = self.root / "mode-backup.undone.json"
        self.mode_file = self.root / "mode"
        self.cache = self.root / "mode-research-cache.json"

    # -- files
    def write(self, path, text):
        if self.dry:
            return
        path.parent.mkdir(parents=True, exist_ok=True)
        temp = path.with_name(path.name + ".tmp")
        temp.write_bytes(text.encode("utf-8"))
        os.replace(temp, path)

    def move(self, source, target):
        """Rename that never overwrites (os.rename alone would replace an empty folder or a file on POSIX)."""
        if os.path.lexists(target):
            raise Bad("target occupied: %s" % target)
        if not self.dry:
            target.parent.mkdir(parents=True, exist_ok=True)
            os.rename(source, target)

    def numbered(self, prefix=""):
        if not self.history.is_dir():
            return []
        pattern = re.compile(re.escape(prefix) + r"(\d{6})\.json$")
        return sorted(p for p in self.history.iterdir() if pattern.match(p.name))

    def next_slot(self, prefix=""):
        used = self.numbered(prefix)
        last = int(used[-1].name[len(prefix):-5]) if used else 0
        return self.history / ("%s%06d.json" % (prefix, last + 1))

    def mode(self):
        try:
            return self.mode_file.read_text(encoding="utf-8-sig").strip() or None
        except (OSError, UnicodeError):
            return None

    # -- backup chain
    def promote(self):
        """With no current backup, the newest older one becomes current."""
        older = self.numbered()
        if not self.current.exists() and older:
            self.move(older[-1], self.current)

    def read(self, path):
        try:
            data = json.loads(path.read_text(encoding="utf-8-sig"))
        except (OSError, ValueError) as error:
            raise Bad("%s: %s" % (path.name, error))
        check(data)
        return data

    def load_current(self):
        path = self.current
        if not path.exists() and self.dry and self.numbered():
            path = self.numbered()[-1]
        if not path.exists():
            raise Bad("no current backup")
        return self.read(path)

    # -- skills and agents
    def protected(self):
        names = set(PROTECTED)
        try:
            files = json.loads((self.root / "workbench-manifest.json").read_text(encoding="utf-8-sig"))["files"]
            names.update(key.split("/")[1] for key in files if key.startswith("skills/"))
        except (OSError, ValueError, KeyError, TypeError):
            pass
        return names

    def is_protected(self, name):
        # Windows and macOS open skills/Coding. as skills/coding
        return name.rstrip(". ").casefold() in {n.casefold() for n in self.protected()}

    def item_path(self, text):
        """A recorded path -> Path directly inside one of the four item folders, else Bad."""
        if not isinstance(text, str) or not text.strip() or "\0" in text:
            raise Bad("empty or invalid path")
        if os.name == "nt":  # records written from Git Bash look like /c/Users/...
            text = re.sub(r"^/([a-zA-Z])/", lambda m: m.group(1).upper() + ":/", text)
        path = Path(os.path.abspath(os.path.expanduser(text)))
        parent = os.path.normcase(os.path.realpath(path.parent))
        for folder in (name for both in FOLDERS for name in both):
            here = self.root / folder
            if parent != os.path.normcase(os.path.realpath(here)):
                continue
            if folder.startswith("agents"):
                if os.path.normcase(os.path.realpath(here)) != os.path.normcase(str(here)):
                    raise Bad("%s is a link; agents are not moved through links" % folder)
                if not path.name.rstrip(". ").casefold().endswith(".md"):
                    raise Bad("not an agent file: %s" % path.name)
            return here / path.name
        raise Bad("not a skill or agent under %s: %s" % (self.root, text))

    def pair(self, entry):
        source, target = self.item_path(entry.get("from")), self.item_path(entry.get("to"))
        if (source.name != target.name or source.parent == target.parent
                or (source.parent.name, target.parent.name) not in FOLDERS + tuple(f[::-1] for f in FOLDERS)):
            raise Bad("a move goes between a folder and its -off folder under the same name")
        return source, target

    def movable(self, source):
        """An agent must be a regular file, never a link."""
        if (source.parent.name.startswith("agents") and os.path.lexists(source)
                and (os.path.islink(source) or not os.path.isfile(source))):
            raise Bad("not a regular agent file: %s" % source.name)

    def keep_on(self, target):
        """Protected items are never turned off. Moving one back is always allowed."""
        if target.parent.name == "skills-off" and self.is_protected(target.name):
            raise Bad("protected skill: %s" % target.name)
        if target.parent.name == "agents-off":
            stem = target.name.rstrip(". ").casefold()
            if stem.endswith(".md"):
                stem = stem[:-3].rstrip(". ")
            if stem in PROTECTED_AGENTS:
                raise Bad("protected agent: %s" % target.name)


def check(data):
    if not isinstance(data, dict) or data.get("version") != 1:
        raise Bad("version is not 1")
    if not isinstance(data.get("modeBefore"), (str, type(None))):
        raise Bad("modeBefore is not text or null")
    for name, keys in KEYS.items():
        items = data.get(name)
        if not isinstance(items, list):
            raise Bad("%s is not an array" % name)
        for item in items:
            if not isinstance(item, dict) or any(key not in item for key in keys):
                raise Bad("a %s entry lacks %s" % (name, "/".join(keys)))


def status(store, args):
    store.promote()
    out = {"mode": store.mode(), "current": None, "problem": None, "older": len(store.numbered()),
           "undone": store.undone.exists()}
    if store.current.exists() or (store.dry and store.numbered()):
        try:
            out["current"] = store.load_current()
        except Bad as error:
            out["problem"] = str(error)
    return out, 0


def skills(store, args):
    found = []
    for folder in ("skills", "skills-off"):
        base = store.root / folder
        for path in sorted(base.iterdir()) if base.is_dir() else []:
            if path.name.startswith(".") or not path.is_dir():
                continue
            try:
                head = (path / "SKILL.md").read_text(encoding="utf-8", errors="ignore")[:4000]
            except OSError:
                head = ""
            match = re.search(r"^description:\s*(.+)$", head, re.M)
            found.append({"name": path.name, "on": folder == "skills", "path": path.as_posix(),
                          "protected": store.is_protected(path.name),
                          "description": (match.group(1) if match else " ".join(head.split()))[:200]})
    return found, 0


def push(store, args):
    return push_core(store, payload(args), args.mode)


def push_core(store, data, mode):
    if not isinstance(data, dict):
        raise Bad("expected one backup object")
    data.setdefault("version", 1)
    data.setdefault("createdAt", time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()))
    data.setdefault("modeBefore", store.mode())
    for name in KEYS:
        data.setdefault(name, [])
    check(data)
    rejected, moves, unchanged = [], [], []
    for name in ("plugins", "connectors"):  # entries that change nothing are not recorded
        data[name] = [e for e in data[name] if bool(e.get("enabledBefore")) != bool(e.get("enabledAfter"))]
    for entry in data["skillMoves"]:
        try:
            source, target = store.pair(entry)
            store.keep_on(target)
            if not os.path.lexists(source):
                if os.path.lexists(target):
                    unchanged.append(entry.get("name"))
                    continue
                raise Bad("nothing to move at %s" % source)
            store.movable(source)
            if os.path.lexists(target):
                raise Bad("target occupied: %s" % target)
        except Bad as error:
            rejected.append({"name": entry.get("name"), "reason": str(error)})
            continue
        moves.append({"name": source.name, "from": source.as_posix(), "to": target.as_posix()})
    data["skillMoves"] = moves
    empty = not (data["plugins"] or data["connectors"] or moves)
    before = data["modeBefore"]
    same = (before or "").split("\n")[0] == mode if mode else before is None
    if empty and same:
        return {"written": False, "rejected": rejected, "unchanged": unchanged}, 0
    new = store.root / "mode-backup.new.json"
    store.write(new, json.dumps(data, indent=2, ensure_ascii=False) + "\n")
    if not store.dry:
        store.read(new)  # an unreadable file must not push the current one down
        slot = store.next_slot() if store.current.exists() else None
        if slot:
            store.move(store.current, slot)
        try:
            store.move(new, store.current)
        except (Bad, OSError):
            if slot:
                store.move(slot, store.current)
            raise
        store.read(store.current)
    return {"written": not store.dry, "backup": data, "rejected": rejected, "unchanged": unchanged}, 0


def run_moves(store, reverse):
    done, failed, unchanged = [], [], []
    for entry in store.load_current()["skillMoves"]:
        try:
            source, target = store.pair(entry)
            if reverse:
                source, target = target, source
            else:
                store.keep_on(target)
            if not os.path.lexists(source):
                if os.path.lexists(target):
                    unchanged.append(entry["name"])
                    continue
                raise Bad("it is at neither place")
            store.movable(source)
            store.move(source, target)
            done.append(entry["name"])
        except (Bad, OSError) as error:
            failed.append({"name": entry.get("name"), "reason": str(error)})
    return {"moved": done, "unchanged": unchanged, "failed": failed, "dryRun": store.dry}, 1 if failed else 0


def apply_moves(store, args):
    return run_moves(store, False)


def revert_moves(store, args):
    return run_moves(store, True)


def pop(store, args):
    store.promote()
    if not (store.current.exists() or (store.dry and store.numbered())):
        raise Bad("no current backup")
    if store.undone.exists():
        store.move(store.undone, store.next_slot("undone-"))
    if not store.dry:
        store.move(store.current, store.undone)
        store.promote()
    return {"popped": not store.dry, "older": len(store.numbered())}, 0


def skip(store, args):
    store.promote()
    if not (store.current.exists() or (store.dry and store.numbered())):
        raise Bad("no current backup")
    slot = store.next_slot("skipped-")
    store.move(store.current, slot)
    if not store.dry:
        store.promote()
    return {"skipped": slot.name, "dryRun": store.dry}, 0


def reset_plan(store, args):
    """Baseline = the oldest record of an item, last = what the newest switch did to it."""
    paths = store.numbered() + store.numbered("skipped-") + [store.current]
    records, failed = [], []
    for path in paths:
        if not path.exists():
            continue
        try:
            records.append((store.read(path), path.name))
        except Bad as error:
            failed.append(str(error))
    records.sort(key=lambda r: (str(r[0].get("createdAt")), r[1]))
    out = {"modeBefore": store.mode(), "plugins": [], "connectors": [], "skillMoves": [], "failed": failed,
           "records": len(records), "orphans": [], "conflicts": []}
    for name, key in (("plugins", "id"), ("connectors", "name")):
        seen = {}
        for data, filename in records:
            for entry in data[name]:
                if not isinstance(entry[key], str):
                    failed.append("%s: skipped a %s entry whose %s is not text" % (filename, name, key))
                    continue
                seen.setdefault(entry[key], [entry.get("enabledBefore"), None])[1] = entry.get("enabledAfter")
        out[name] = [{key: item, "enabledBefore": True, "enabledAfter": False}
                     for item, (before, last) in sorted(seen.items()) if not before and last]
    moves = {}
    for data, filename in records:
        for entry in data["skillMoves"]:
            if not isinstance(entry["name"], str):
                failed.append("%s: skipped a skillMoves entry whose name is not text" % filename)
                continue
            moves.setdefault(entry["name"], [entry["from"], None])[1] = entry["to"]
    for name, (origin, last) in sorted(moves.items()):
        try:
            source, target = store.pair({"from": last, "to": origin})
            store.movable(source)
        except Bad as error:
            if last != origin and "same name" not in str(error):
                failed.append("%s: %s" % (name, error))
            continue
        if os.path.lexists(source) and not os.path.lexists(target):
            out["skillMoves"].append({"name": name, "from": source.as_posix(), "to": target.as_posix()})
        elif os.path.lexists(source) and os.path.lexists(target):
            out["conflicts"].append({"name": name, "from": source.as_posix(), "to": target.as_posix()})
    for on, off_name in FOLDERS:
        off = store.root / off_name
        for path in sorted(off.iterdir()) if off.is_dir() else []:
            if path.name.startswith(".") or path.name in moves:
                continue
            if on == "skills":
                if not path.is_dir():
                    continue
            elif not path.name.casefold().endswith(".md"):
                continue
            else:
                try:
                    store.item_path(str(path))
                    store.movable(path)
                except Bad as error:
                    failed.append("%s: %s" % (path.name, error))
                    continue
            target = store.root / on / path.name
            item = {"name": path.name, "from": path.as_posix(), "to": target.as_posix()}
            if os.path.lexists(target):
                out["conflicts"].append(item)
                continue
            out["orphans"].append(item)
            if args.include_orphans:
                out["skillMoves"].append(item)
    return out, 0


def set_mode(store, args):
    text = args.value.replace("\\n", "\n").strip()
    if not text:
        raise Bad("empty mode")
    store.write(store.mode_file, text + "\n")
    return {"mode": text, "dryRun": store.dry}, 0


def clear_mode(store, args):
    if not store.dry and store.mode_file.exists():
        store.mode_file.unlink()
    return {"mode": None, "dryRun": store.dry}, 0


def cache_entries(store):
    try:
        data = json.loads(store.cache.read_text(encoding="utf-8-sig"))
        if data["version"] == 1 and isinstance(data["entries"], dict):
            return data["entries"]
    except (OSError, ValueError, KeyError, TypeError):
        pass
    return {}


def cache_get(store, args):
    entry = cache_entries(store).get(args.value)
    try:
        age = time.time() - float(entry["savedAt"])
        if 0 <= age <= TTL:
            return {"hit": True, "ageDays": int(age // 86400), "items": entry["items"]}, 0
    except (TypeError, KeyError, ValueError):
        pass
    return {"hit": False}, 0


def cache_put(store, args):
    entries = cache_entries(store)
    entries[args.value] = {"savedAt": time.time(), "items": payload(args)}
    store.write(store.cache, json.dumps({"version": 1, "entries": entries}, indent=2, ensure_ascii=False) + "\n")
    return {"saved": not store.dry}, 0


def clear_cache(store, args):
    found = store.cache.is_file()
    if found and not store.dry:
        store.cache.unlink()
    return {"cleared": found and not store.dry, "found": found}, 0


# -- one-call batch engine
WORK_MODES = ("coding", "document", "research", "data")
MODES = ("default",) + WORK_MODES
PRESETS = {
    "coding": "code coding test testing debug lint git build compile refactor typescript python javascript rust golang java "
              "language-server lsp implement architect api 코딩 코드 테스트 디버그 빌드 리팩토링",
    "document": "document docx word pdf powerpoint pptx slide slides spreadsheet xlsx excel office presentation report letter "
                "문서 보고서 제안서 슬라이드 번역",
    "research": "research literature citation citations paper papers survey fact-check scholar academic "
                "리서치 조사 논문 팩트체크",
    "data": "data dataset csv sql pandas analysis analytics chart plot notebook statistic statistics visualization database "
            "hugging dashboard 데이터 분석 차트 엑셀 통계",
}
# per-mode agent policy: which agents are on; the other mode-bound agents are parked in agents-off/
AGENT_POLICY = {
    "coding": {"on": ("implementer", "debugger", "architect"), "off": ()},
    "data": {"on": ("implementer", "debugger"), "off": ("architect",)},
    "document": {"on": ("implementer",), "off": ("debugger", "architect")},
    "research": {"on": (), "off": ("implementer", "debugger", "architect")},
}
GENERAL = "git handoff memory planning plan review commit search helper"
PLUGIN_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,80}(@[A-Za-z0-9][A-Za-z0-9._-]{0,80})?")
OFFICIAL_MARKETPLACES = ("claude-plugins-official", "anthropic-agent-skills", "claude-code-plugins")
REASONS_KO = {
    "protected": "보호된 항목이라 그대로 둡니다",
    "protected restored": "필수 보호 항목이라 다시 켭니다",
    "general helper": "어디서나 쓰는 도우미라 그대로 둡니다",
    "this project mentions it": "이 프로젝트에서 쓰는 항목이라 그대로 둡니다",
    "serves other modes only": "다른 모드에서만 쓰여서 끕니다",
    "unclear, kept": "용도가 불분명해서 그대로 둡니다",
    "agent policy": "이 모드의 에이전트 설정에 따릅니다",
    "stays off": "지금은 필요 없어서 꺼 둡니다",
    "official listing": "공식 목록에 있는 플러그인입니다",
    "not install-ready (unofficial or no claude CLI)": "공식 플러그인이 아니거나 claude CLI가 없어 설치하지 않습니다",
}


def official_id(pid):
    return isinstance(pid, str) and "@" in pid and pid.rsplit("@", 1)[1] in OFFICIAL_MARKETPLACES


def reason_text(reason, lang):
    if lang != "ko":
        return reason
    if reason in REASONS_KO:
        return REASONS_KO[reason]
    if reason.startswith("serves "):
        return "%s 모드에 맞는 항목입니다" % reason[7:]
    return reason
TEXT = {
    "ko": {"scope": "이 플러그인은 사용자 범위가 아니라 자동으로 바꾸지 않습니다. /plugin 메뉴에서 직접 켜거나 끄세요.",
           "auth": "직접 로그인이 필요합니다. 설정(/mcp 또는 claude.ai 설정)에서 '%s' 항목을 눌러 로그인하세요.",
           "web": "claude.ai 웹 설정에서만 바꿀 수 있습니다. '%s' 항목을 직접 켜거나 끄세요.",
           "connector": "커넥터 '%s'는 claude.ai 설정 또는 /mcp 메뉴에서 직접 되돌리세요.",
           "install": "공식 마켓플레이스 플러그인이 아니라 자동 설치하지 않습니다. 직접 확인한 뒤 /plugin 메뉴에서 설치하세요."},
    "en": {"scope": "This plugin is not user scope, so it is left alone. Turn it on or off yourself in the /plugin menu.",
           "auth": "A login is needed. Open settings (/mcp or claude.ai settings) and click '%s' to sign in.",
           "web": "Only claude.ai web settings can change this. Switch '%s' on or off there yourself.",
           "connector": "Connector '%s' must be switched back in claude.ai settings or the /mcp menu.",
           "install": "Not from an official marketplace, so it is not installed automatically. Review it and install it yourself in the /plugin menu."},
}


def words(text):
    return {w for w in re.findall(r"[a-z0-9][a-z0-9-]*", text.casefold()) if len(w) > 1}


def hits(text, keys):
    found = 0
    low = text.casefold()
    for key in keys.split():
        if re.search(r"(?<![가-힣a-z0-9])" + re.escape(key) + r"(?:e?s)?(?![a-z0-9])", low):
            found += 1
    return found


def project_text(directory):
    chunks = []
    for name in ("CLAUDE.md", "package.json", "pyproject.toml"):
        try:
            chunks.append((Path(directory) / name).read_text(encoding="utf-8", errors="ignore")[:20000])
        except OSError:
            pass
    return "\n".join(chunks).casefold()


def referenced(name, text):
    name = name.casefold().removesuffix(".md")
    return len(name) >= 3 and bool(re.search(r"(?<![a-z0-9-])" + re.escape(name) + r"(?![a-z0-9-])", text))


def which_claude():
    """PATH lookup that never returns a binary from the current folder (Windows searches it first)."""
    here = os.path.normcase(os.path.abspath(os.getcwd()))
    for entry in os.environ.get("PATH", "").split(os.pathsep):
        if not entry or os.path.normcase(os.path.abspath(entry)) == here:
            continue
        # not shutil.which: on Windows it tries the current folder before `path`, hiding the real one
        for ext in os.environ.get("PATHEXT", ".EXE;.CMD;.BAT").split(";") if os.name == "nt" else [""]:
            found = os.path.join(entry, "claude" + ext)
            if os.path.isfile(found) and os.access(found, os.X_OK):
                return found
    return None


def claude_argv():
    env = os.environ.get("WORKBENCH_CLAUDE_BIN")
    if env:
        if env.lstrip().startswith("["):
            try:
                value = json.loads(env)
                if isinstance(value, list) and value and all(isinstance(v, str) for v in value):
                    return value
            except ValueError:
                pass
            return None
        return [env]
    found = which_claude()
    return [found] if found else None


def run_claude(prefix, args, timeout=60):
    try:
        done = subprocess.run(prefix + args, capture_output=True, timeout=timeout, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError) as error:
        return None, str(error)
    return done.returncode, done.stdout.decode("utf-8", "replace")


def manifest_description(path):
    """The description in <installPath>/.claude-plugin/plugin.json (the list output has none); "" if unreadable."""
    try:
        with open(os.path.join(str(path), ".claude-plugin", "plugin.json"), encoding="utf-8-sig") as f:
            return str(json.load(f).get("description") or "")
    except (OSError, ValueError, AttributeError, TypeError):
        return ""


def plugin_state(prefix):
    """-> ({id: {scope, enabled, description}}, None) or (None, why)."""
    if not prefix:
        return None, "claude CLI not found"
    code, out = run_claude(prefix, ["plugin", "list", "--json"], 30)
    if code != 0:
        return None, "claude plugin list failed"
    try:
        data = json.loads(out)
    except ValueError:
        return None, "claude plugin list gave no JSON"
    if isinstance(data, dict):
        data = data.get("plugins") or data.get("installed") or []
    state = {}
    for item in data if isinstance(data, list) else []:
        if isinstance(item, dict) and isinstance(item.get("id") or item.get("name"), str):
            state[item.get("id") or item.get("name")] = {
                "scope": item.get("scope") or "user", "enabled": bool(item.get("enabled", True)),
                "description": (str(item.get("description") or "") or manifest_description(item.get("installPath")))[:200]}
    return state, None


def plugin_call(prefix, action, pid):
    code, out = run_claude(prefix, ["plugin", action, pid, "--scope", "user", "--json"])
    if code != 0:
        return False
    try:
        return json.loads(out).get("outcome") == "ok"
    except (ValueError, AttributeError):
        return bool(re.search(r'"outcome"\s*:\s*"ok"', out))


def resolve_ops(wanted, dry, lang="en"):
    """wanted = [(action, id)] with action enable|disable|install -> what really has to run."""
    out = {"ops": [], "unchanged": [], "manual_only": [], "failed": [], "prefix": None}
    valid = []
    for action, pid in wanted:
        if action not in ("enable", "disable", "install") or not isinstance(pid, str) or not PLUGIN_ID.fullmatch(pid):
            out["failed"].append({"id": str(pid)[:80], "reason": "invalid plugin id or action"})
        elif action == "install" and not official_id(pid):
            out["manual_only"].append({"kind": "plugin", "id": pid, "name": pid, "instruction": TEXT[lang]["install"]})
        else:
            valid.append((action, pid))
    if dry:
        out["ops"] = [{"action": a, "id": i, "enabledBefore": a != "install" and a == "disable"} for a, i in valid]
        return out
    if not valid:
        return out
    prefix = claude_argv()
    state, why = plugin_state(prefix)
    if state is None:
        out["failed"] += [{"id": i, "reason": why} for _, i in valid]
        return out
    out["prefix"] = prefix
    for action, pid in valid:
        have = state.get(pid)
        if have is None:
            if action == "install":
                out["ops"].append({"action": action, "id": pid, "enabledBefore": False})
            else:
                out["unchanged"].append({"id": pid, "reason": "not installed"})
        elif have["scope"] != "user":
            out["manual_only"].append({"kind": "plugin", "id": pid, "name": pid, "instruction": TEXT[lang]["scope"]})
        elif action == "install" or have["enabled"] == (action == "enable"):
            out["unchanged"].append({"id": pid, "reason": "already so"})
        else:
            out["ops"].append({"action": action, "id": pid, "enabledBefore": have["enabled"]})
    return out


def run_ops(resolved, done=None):
    done, failed = ([] if done is None else done), []
    prefix = resolved["prefix"]
    for op in resolved["ops"]:
        if plugin_call(prefix, op["action"], op["id"]) or plugin_call(prefix, op["action"], op["id"]):
            done.append(op)
        else:
            failed.append({"id": op["id"], "reason": "%s failed twice" % op["action"]})
    if done:
        state, _ = plugin_state(prefix)
        for op in list(done):
            have = (state or {}).get(op["id"])
            if state is None or have is None or have["enabled"] != (op["action"] != "disable"):
                done.remove(op)
                failed.append({"id": op["id"], "reason": "state not changed after %s" % op["action"]})
    return done, failed


def item_name(kind, ident):
    return ident + ".md" if kind == "agent" else ident


def file_description(file, head):
    try:
        import catalog_render
        text = catalog_render._file_description(str(file))
    except Exception:
        text = ""
    return text or " ".join(head.split())


def scan_local(store):
    items = []
    for kind, (on, off) in (("skill", FOLDERS[0]), ("agent", FOLDERS[1])):
        for folder in (on, off):
            base = store.root / folder
            for path in sorted(base.iterdir()) if base.is_dir() else []:
                if path.name.startswith("."):
                    continue
                if kind == "skill":
                    if not path.is_dir():
                        continue
                    ident, file = path.name, path / "SKILL.md"
                else:
                    if not path.name.casefold().endswith(".md") or not path.is_file():
                        continue
                    ident, file = path.name[:-3], path
                try:
                    head = file.read_text(encoding="utf-8", errors="ignore")[:4000]
                except OSError:
                    head = ""
                desc = file_description(file, head)[:200].strip("\"' ")
                protected = (store.is_protected(ident) if kind == "skill" else ident.casefold() in PROTECTED_AGENTS)
                items.append({"kind": kind, "id": ident, "on": folder == on, "description": desc, "protected": protected})
    return items


def judge(mode, ident, desc, on, protected, ref, enabled_kind="local", kind="skill"):
    """-> (decision enable|disable|keep, reason)."""
    if protected:
        return ("keep", "protected") if on else ("enable", "protected restored")
    if kind == "agent":
        policy = AGENT_POLICY[mode]
        if ident in policy["on"] or ident in policy["off"]:
            if ident in policy["on"]:
                return ("keep", "agent policy") if on else ("enable", "agent policy")
            return ("disable", "agent policy") if on else ("keep", "agent policy")
    text = ident + " " + desc
    own = hits(text, PRESETS[mode])
    other = max(hits(text, PRESETS[m]) for m in WORK_MODES if m != mode)
    if hits(text, GENERAL) and not own:
        return "keep", "general helper"
    if on:
        if ref:
            return "keep", "this project mentions it"
        if own:
            return "keep", "serves %s" % mode
        if other:
            return "disable", "serves other modes only"
        return "keep", "unclear, kept"
    if own or ref:
        return "enable", "serves %s" % mode if own else "this project mentions it"
    return "keep", "stays off"


def plan_core(store, mode, lang, project_dir, extra):
    ptext = project_text(project_dir)
    plan = {"mode": mode, "lang": lang, "modeBefore": store.mode(), "auto_enable": [], "auto_disable": [], "keep": [],
            "manual_only": [], "plugins": "ok"}
    bucket = {"enable": plan["auto_enable"], "disable": plan["auto_disable"], "keep": plan["keep"]}
    for item in scan_local(store):
        decision, reason = judge(mode, item["id"], item["description"], item["on"], item["protected"],
                                 referenced(item["id"], ptext), kind=item["kind"])
        entry = {"kind": item["kind"], "id": item["id"], "name": item["id"], "description": item["description"][:120],
                 "reason": reason}
        if decision != "keep":
            entry["action"] = "move"
        bucket[decision].append(entry)
    prefix = claude_argv()
    state, why = plugin_state(prefix)
    if state is None:
        plan["plugins"] = "skipped: %s" % why
        state = {}
    for pid, have in sorted(state.items()):
        decision, reason = judge(mode, pid, have["description"], have["enabled"], False, referenced(pid.split("@")[0], ptext))
        entry = {"kind": "plugin", "id": pid, "name": pid, "description": have["description"][:120], "reason": reason}
        if decision != "keep" and have["scope"] != "user":
            plan["manual_only"].append(dict(entry, instruction=TEXT[lang]["scope"]))
        elif decision == "keep":
            bucket["keep"].append(entry)
        else:
            bucket[decision].append(dict(entry, action=decision))
    for extra_item in (extra.get("install") or []) if isinstance(extra, dict) else []:
        pid = extra_item.get("id") if isinstance(extra_item, dict) else None
        if not isinstance(pid, str) or not PLUGIN_ID.fullmatch(pid) or pid in state:
            continue
        entry = {"kind": "plugin", "id": pid, "name": pid, "description": str(extra_item.get("description") or "")[:120]}
        if extra_item.get("official") and official_id(pid) and plan["plugins"] == "ok":
            plan["auto_enable"].append(dict(entry, action="install", reason="official listing"))
        else:
            plan["keep"].append(dict(entry, reason="not install-ready (unofficial or no claude CLI)"))
    for extra_item in (extra.get("manual") or []) if isinstance(extra, dict) else []:
        if isinstance(extra_item, dict) and extra_item.get("name"):
            text = TEXT[lang]["web" if extra_item.get("web") else "auth"] % extra_item["name"]
            plan["manual_only"].append({"kind": "connector", "id": str(extra_item["name"]), "name": str(extra_item["name"]),
                                        "instruction": str(extra_item.get("instruction") or text)[:200]})
    return plan


def lang_of(args):
    return args.lang if args.lang in ("ko", "en") else "en"


def plan_mode(store, args):
    mode = args.value
    if mode not in WORK_MODES:
        raise Bad("MODE must be one of %s (default: reset-to-default)" % ", ".join(WORK_MODES))
    extra = {}
    if args.file:
        extra = payload(args)
    plan = plan_core(store, mode, lang_of(args), args.project_dir or os.getcwd(), extra)
    if args.out or args.save_plan:
        target = Path(os.path.expanduser(args.out)) if args.out else store.root / "workbench-state" / "mode-plan.json"
        if os.path.islink(target):
            raise Bad("refusing to write through a symlink: %s" % target)
        target.parent.mkdir(parents=True, exist_ok=True)
        fd, temp = tempfile.mkstemp(prefix=target.name + ".", suffix=".tmp", dir=str(target.parent))
        try:
            with os.fdopen(fd, "wb") as handle:
                handle.write((json.dumps(plan, indent=2, ensure_ascii=False) + "\n").encode("utf-8"))
            os.replace(temp, target)
        except BaseException:
            if os.path.exists(temp):
                os.unlink(temp)
            raise
        plan["planFile"] = str(target)
    return plan, 0


def read_plan(args):
    plan = payload(argparse.Namespace(file=args.plan))
    if not isinstance(plan, dict):
        raise Bad("a plan is one JSON object")
    for key in ("auto_enable", "auto_disable"):
        if not isinstance(plan.get(key, []), list):
            raise Bad("%s is not an array" % key)
    return plan


def planned(plan):
    moves, plugins, bad = [], [], []
    for key, to_off in (("auto_enable", False), ("auto_disable", True)):
        for entry in plan.get(key) or []:
            if not isinstance(entry, dict) or not isinstance(entry.get("id"), str):
                bad.append({"id": "?", "reason": "malformed entry"})
                continue
            kind, ident = entry.get("kind"), entry["id"]
            if kind in ("skill", "agent"):
                moves.append((kind, ident, to_off))
            elif kind == "plugin":
                action = entry.get("action") or ("disable" if to_off else "enable")
                if (to_off and action != "disable") or (not to_off and action not in ("enable", "install")):
                    bad.append({"id": ident, "reason": "plugin action not allowed here: %s" % action})
                else:
                    plugins.append((action, ident))
            else:
                bad.append({"id": ident, "reason": "unknown kind"})
    return moves, plugins, bad


def move_entries(store, moves):
    out = []
    for kind, ident, to_off in moves:
        on, off = FOLDERS[0 if kind == "skill" else 1]
        name = item_name(kind, ident)
        a, b = (on, off) if to_off else (off, on)
        out.append({"name": name, "from": str(store.root / a / name), "to": str(store.root / b / name)})
    return out


def trim_backup_plugins(store, done):
    ids = {o["id"] for o in done}
    try:
        data = store.read(store.current)
        data["plugins"] = [e for e in data.get("plugins", []) if e.get("id") in ids]
        store.write(store.current, json.dumps(data, indent=2, ensure_ascii=False) + "\n")
    except (Bad, OSError):
        pass


def apply_batch(store, backup_moves, plugin_resolved, mode, mode_text, mode_before, clear_cache=False, lang="en"):
    """Shared by apply-plan and reset-exec: backup first (atomic), then moves, then plugins, then verify."""
    data = {"modeBefore": mode_before, "plugins": [
        {"id": o["id"], "enabledBefore": o["enabledBefore"], "enabledAfter": o["action"] != "disable"}
        for o in plugin_resolved["ops"]], "connectors": [], "skillMoves": backup_moves}
    pushed = push_core(store, data, mode)[0]
    out = {"rejected": pushed["rejected"], "unchanged_moves": pushed.get("unchanged", []), "written": pushed["written"], "moved": [], "plugins": []}
    conflicts = [{"name": r["name"], "reason": r["reason"]} for r in pushed["rejected"]]
    failed = list(plugin_resolved["failed"])
    out["conflicts"], out["failed"] = conflicts, failed
    if store.dry:
        out["wouldMove"] = [m["name"] for m in pushed["backup"]["skillMoves"]] if "backup" in pushed else []
        out["wouldRun"] = [[o["action"], o["id"], "--scope", "user"] for o in plugin_resolved["ops"]]
        return out
    if not pushed["written"]:
        return out
    clear_mode(store, None)
    moved = run_moves(store, False)[0]
    out["moved"] = moved["moved"]
    failed += [{"name": f["name"], "reason": f["reason"]} for f in moved["failed"]]
    done = []
    try:
        done, bad = run_ops(plugin_resolved, done)
    finally:  # keep only plugin changes that really happened (also when interrupted)
        trim_backup_plugins(store, done)
    out["plugins"] = [{"id": o["id"], "action": o["action"]} for o in done]
    failed += bad
    if mode_text:
        store.write(store.mode_file, mode_text + "\n")
        out["mode"] = mode_text
    return out


def apply_plan(store, args):
    plan = read_plan(args)
    mode = plan.get("mode") or args.value
    if mode not in WORK_MODES:
        raise Bad("plan mode must be one of %s" % ", ".join(WORK_MODES))
    lang = lang_of(args) if args.lang else (plan.get("lang") if plan.get("lang") in ("ko", "en") else "en")
    if "modeBefore" in plan and plan["modeBefore"] != store.mode():
        raise Bad("the plan is stale: the mode changed since it was made. Run plan-mode again and apply the new plan.")
    moves, plugins, bad = planned(plan)
    resolved = resolve_ops(plugins, store.dry, lang)
    resolved["failed"] += bad
    store.promote()
    out = apply_batch(store, move_entries(store, moves), resolved, mode, str(plan.get("mode_text") or mode), store.mode(),
                      lang=lang)
    out.update({"dryRun": store.dry, "unchanged": resolved["unchanged"],
                "manual_only": resolved["manual_only"] + [m for m in plan.get("manual_only") or [] if isinstance(m, dict)]})
    return out, 1 if out["failed"] else 0


def undo_plan(store, args):
    store.promote()
    if not (store.current.exists() or (store.dry and store.numbered())):
        return {"status": "already undone" if store.undone.exists() else "nothing to undo"}, 0
    try:
        backup = store.load_current()
    except Bad as error:
        return {"problem": str(error), "hint": "ask whether to run skip"}, 2
    wanted = [("enable" if e.get("enabledBefore") else "disable", e["id"]) for e in backup["plugins"] if isinstance(e["id"], str)]
    resolved = resolve_ops(wanted, store.dry, lang_of(args))
    moved = run_moves(store, True)[0]
    failed = list(resolved["failed"]) + [{"name": f["name"], "reason": f["reason"]} for f in moved["failed"]]
    out = {"createdAt": backup.get("createdAt"), "older": len(store.numbered()), "moved": moved["moved"],
           "unchanged": moved["unchanged"] + resolved["unchanged"], "plugins": [], "dryRun": store.dry,
           "manual_only": resolved["manual_only"] + [
               {"kind": "connector", "id": str(c["name"]), "name": str(c["name"]), "instruction": TEXT[lang_of(args)]["connector"] % c["name"]}
               for c in backup["connectors"]]}
    if store.dry:
        out["wouldRun"] = [[o["action"], o["id"], "--scope", "user"] for o in resolved["ops"]]
    else:
        done, bad = run_ops(resolved)
        out["plugins"] = [{"id": o["id"], "action": o["action"]} for o in done]
        failed += bad
        before = backup["modeBefore"]
        if before:
            set_mode(store, argparse.Namespace(value=before))
        else:
            clear_mode(store, None)
    out["failed"] = failed
    if not failed and not store.dry:
        out["popped"] = pop(store, args)[0]["popped"]
    return out, 1 if failed else 0


def reset_exec(store, args):
    plan = reset_plan(store, args)[0]
    resolved = resolve_ops([("disable", e["id"]) for e in plan["plugins"]], store.dry, lang_of(args))
    manual = resolved["manual_only"] + [
        {"kind": "connector", "id": str(c["name"]), "name": str(c["name"]), "instruction": TEXT[lang_of(args)]["connector"] % c["name"]}
        for c in plan["connectors"]]
    if not (resolved["ops"] or resolved["failed"] or plan["skillMoves"] or plan["failed"] or store.mode() not in (None, "default") or args.clear_cache):
        return {"baseline": True, "orphans": plan["orphans"], "conflicts": plan["conflicts"], "manual_only": manual}, 0
    out = apply_batch(store, plan["skillMoves"], resolved, None, None, store.mode())
    out["failed"] += [{"name": "reset-plan", "reason": f} for f in plan["failed"]]
    if args.clear_cache and not store.dry and out["written"] is not None:
        out["cacheCleared"] = clear_cache(store, args)[0]["cleared"]
    out.update({"dryRun": store.dry, "orphans": plan["orphans"], "manual_only": manual, "unchanged": resolved["unchanged"]})
    out["conflicts"] += plan["conflicts"]
    return out, 1 if out["failed"] else 0


def reset_to_default(store, args):
    """reset-exec (undoable), then mode `default`. A failure puts the mode file back as it was."""
    before = store.mode_file.read_bytes() if store.mode_file.is_file() else None
    done = False
    try:
        out, code = reset_exec(store, args)
        done = code == 0
    finally:
        if not done and not store.dry:
            if before is None:
                clear_mode(store, None)
            else:
                store.mode_file.write_bytes(before)
    if done:
        store.write(store.mode_file, "default\n")
        out["mode"] = "default"
    out["dryRun"] = store.dry
    return out, code


def load_render():
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    try:
        import catalog_render
    except ImportError:
        raise Bad("catalog_render.py is missing next to mode_backup.py")
    return catalog_render


def emit_cards(store, args, catalog_render, items, lang, mode=None):
    out = {"count": len(items)}

    def call(function, *rest, **extra):
        for kw in ({"lang": lang, **extra}, {"lang": lang}, {}):
            try:
                return function(items, *rest, **kw)
            except TypeError:
                if not kw:
                    raise
    try:
        out["cards"] = call(catalog_render.render_cards)
        if args.html is not None:
            try:
                target = Path(catalog_render.html_target(args.html, lang, create=not store.dry))
            except ValueError as error:
                raise Bad(str(error))
            if not store.dry:
                catalog_render.write_html(target, str(call(catalog_render.render_html, mode=mode)))
            out["html"] = str(target)
            if args.open and not store.dry:
                import webbrowser
                webbrowser.open(target.resolve().as_uri())
    except (AttributeError, TypeError, ValueError) as error:
        raise Bad("catalog_render API mismatch: %s" % error)
    return out, 0


def render_cards(store, args):
    catalog_render = load_render()
    lang = lang_of(args)
    if args.from_plan:
        if args.from_plan not in WORK_MODES:
            raise Bad("MODE must be one of %s" % ", ".join(WORK_MODES))
        plan = plan_core(store, args.from_plan, lang, args.project_dir or os.getcwd(), payload(args) if args.file else {})
    else:
        plan = read_plan(args)
        if not args.lang and plan.get("lang") in ("ko", "en"):
            lang = plan["lang"]
    items = []
    for key, status in (("auto_enable", "enable"), ("auto_disable", "disable"), ("keep", "keep"), ("manual_only", "manual")):
        for entry in plan.get(key) or []:
            if isinstance(entry, dict):
                items.append({"id": str(entry.get("id")), "kind": str(entry.get("kind", "")), "name": str(entry.get("name") or entry.get("id")),
                              "description": str(entry.get("description") or ""), "status": status,
                              "note": str(entry.get("instruction") or reason_text(str(entry.get("reason") or ""), lang))})
    plan_mode = args.from_plan or plan.get("mode")
    return emit_cards(store, args, catalog_render, items, lang, mode=plan_mode if plan_mode in WORK_MODES else None)


def live_cards(store, args):
    """Cards of the real on/off state (same scanner as tools/catalog_view.py --live); read-only."""
    catalog_render = load_render()
    lang = args.lang if args.lang in ("ko", "en") else "ko"
    try:
        items = catalog_render.live_items(store.root)
    except AttributeError as error:
        raise Bad("catalog_render API mismatch: %s" % error)
    try:
        live_mode = str(store.mode() or "").strip()
    except Exception:
        live_mode = ""
    return emit_cards(store, args, catalog_render, items, lang, mode=live_mode if live_mode in MODES else None)


def payload(args):
    try:
        text = Path(args.file).read_text(encoding="utf-8-sig") if args.file else sys.stdin.buffer.read().decode("utf-8-sig")
        return json.loads(text)
    except (OSError, ValueError) as error:
        raise Bad("input is not valid JSON: %s" % error)


COMMANDS = {"status": status, "skills": skills, "push": push, "apply-moves": apply_moves, "revert-moves": revert_moves,
            "pop": pop, "skip": skip, "reset-plan": reset_plan, "set-mode": set_mode, "clear-mode": clear_mode,
            "plan-mode": plan_mode, "apply-plan": apply_plan, "undo-plan": undo_plan, "reset-exec": reset_exec,
            "reset-to-default": reset_to_default,
            "render-cards": render_cards, "live-cards": live_cards, "cache-get": cache_get, "cache-put": cache_put, "clear-cache": clear_cache}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("command", choices=sorted(COMMANDS))
    ap.add_argument("value", nargs="?", help="mode text or cache key")
    ap.add_argument("--mode", help="push: the mode being switched to (omit for a reset)")
    ap.add_argument("--file", help="read JSON from this file instead of stdin")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--include-orphans", action="store_true", help="reset-plan: also move back unrecorded skills and agents")
    ap.add_argument("--plan", help="apply-plan, render-cards: plan JSON file (default stdin)")
    ap.add_argument("--from-plan", help="render-cards: build the plan for this MODE first")
    ap.add_argument("--out", help="plan-mode: write the plan JSON to this file")
    ap.add_argument("--save-plan", action="store_true", help="plan-mode: write to <claude dir>/workbench-state/mode-plan.json")
    ap.add_argument("--lang", default=None)
    ap.add_argument("--project-dir")
    ap.add_argument("--html", nargs="?", const="", default=None)
    ap.add_argument("--open", action="store_true")
    ap.add_argument("--clear-cache", action="store_true")
    ap.add_argument("--claude-dir", default=os.environ.get("CLAUDE_CONFIG_DIR") or "~/.claude")
    args = ap.parse_args(argv)
    if args.command in ("plan-mode",) and args.value is None:
        ap.error("plan-mode needs a MODE")
    if args.command in ("set-mode", "cache-get", "cache-put") and args.value is None:
        ap.error("%s needs a value" % args.command)
    try:
        out, code = COMMANDS[args.command](Store(args.claude_dir, args.dry_run), args)
    except Bad as error:
        out, code = {"error": str(error)}, 2
    except OSError as error:
        out, code = {"error": str(error)}, 1
    except Exception as error:  # the caller always gets JSON
        out, code = {"error": "%s: %s" % (type(error).__name__, error)}, 1
    text = json.dumps(out, indent=2, ensure_ascii=False) + "\n"
    sys.stdout.buffer.write(text.encode("utf-8", "backslashreplace"))  # a lone surrogate stays a JSON escape
    return code


if __name__ == "__main__":
    sys.exit(main())
