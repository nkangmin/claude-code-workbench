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
One-call batch commands (a plan is JSON; plugin calls always use --scope user; only reset-to-default uninstalls,
and only plugins a mode itself installed):
  plan-mode MODE [--lang ko|en] [--project-dir D] [--file EXTRA] [--out FILE | --save-plan]   scan local skills, agents and plugins -> one plan
                         EXTRA = {"install":[{id,official,description}], "mcp":[{name,config}], "skills":[{name,source}]}
  apply-plan [--plan FILE|stdin] [--dry-run]    push the backup, move everything, toggle plugins, verify, set the mode
  undo-plan [--dry-run]                         the full reverse of the current backup, then pop it
  reset-exec [--include-orphans] [--clear-cache] [--dry-run]   back to the baseline (the backup is kept for undo-plan)
  render-cards [--plan FILE|stdin | --from-plan MODE] [--lang L] [--html [OUT]] [--open]   cards via catalog_render.py
  live-cards [--lang ko|en] [--html [OUT]] [--open]   cards of the real on/off state (read-only; works from any folder)
  verify                 Before -> After for the 4 layers (plugins, MCP servers, external skills, local skills/agents),
                         read from disk and the CLI, plus every recorded change that is not in effect (exit 1)
  clear-pending          drop MCP configs that plan-mode set aside (run on Cancel; apply-plan and plan-mode do it too)
Four layers: plugins (`claude plugin enable|disable|install --scope user`; @synced ones too; workbench is never turned
off), user MCP servers (`claude mcp add-json|remove --scope user`, only servers the modes added are ever removed),
external skills (copied from <claude dir>/plugins/marketplaces into skills/, parked in skills-off/ when unwanted) and
local skills/agents (moved). What the modes added or toggled is kept in workbench-state/managed.json; Default
(reset-exec) removes managed MCP servers, parks managed external skills and puts plugins back as they were before modes.
reset-to-default goes further for plugins: all are turned off except @builtin, @inline (the mode bar) and workbench.
Plugins a mode installed (installedByMode in managed.json) are uninstalled with --keep-data; undo-plan installs them again.
Removed MCP configs stay in the backup so undo restores them; env and header values are never printed.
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
PROTECTED = {"coding", "document", "research", "data", "mode-reset", "handoff", "find-skills",
             "team", "kit-init", "orchestrate", "safe-ask", "start", "fix", "check", "idea", "hf-models",
             "기본", "mode-default", "코딩", "문서", "데이터", "리서치", "mode-pick", "design", "디자인"}
# agents that are never turned off
PROTECTED_AGENTS = {"scout", "web-reader", "reviewer", "chief-orchestrator", "guide"}
FOLDERS = (("skills", "skills-off"), ("agents", "agents-off"))
KEYS = {"plugins": ("id", "enabledBefore"), "connectors": ("name", "enabledBefore"), "skillMoves": ("name", "from", "to")}
# optional backup lists (older backups lack them): allowed actions
LAYER_ACTIONS = {"mcp": ("add", "remove"), "externalSkills": ("add", "park", "unpark")}
EXT_REVERSE = {"add": "park", "park": "unpark", "unpark": "park"}
LAYERS = ("plugins", "mcp", "externalSkills", "local")
SECRET_KEYS = ("env", "headers")
SERVER_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}")
SKILL_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}")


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
    for name, actions in LAYER_ACTIONS.items():
        items = data.get(name, [])
        if not isinstance(items, list):
            raise Bad("%s is not an array" % name)
        for item in items:
            if not isinstance(item, dict) or not isinstance(item.get("name"), str) or item.get("action") not in actions:
                raise Bad("a %s entry lacks name/action" % name)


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
    for name in list(KEYS) + list(LAYER_ACTIONS):
        data.setdefault(name, [])
    check(data)
    rejected, moves, unchanged = [], [], []
    for name in ("plugins", "connectors"):  # entries that change nothing are not recorded
        data[name] = [e for e in data[name] if e.get("uninstalled")
                      or bool(e.get("enabledBefore")) != bool(e.get("enabledAfter"))]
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
    empty = not (data["plugins"] or data["connectors"] or moves or data["mcp"] or data["externalSkills"])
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
    external = {n.casefold() for n in load_managed(store)["skills"]}  # their own layer: parked by Default
    for data, filename in records:
        for entry in data["skillMoves"]:
            if not isinstance(entry["name"], str):
                failed.append("%s: skipped a skillMoves entry whose name is not text" % filename)
                continue
            if entry["name"].casefold() in external:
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
            if path.name.startswith(".") or path.name in moves or (on == "skills" and path.name.casefold() in external):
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
WORK_MODES = ("coding", "document", "research", "data", "design")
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
    "design": "frontend-design ui ux figma mockup wireframe prototype svg animation lottie poster logo branding typography "
              "illustration icon 디자인 시안 포스터 로고 브랜드 모션 일러스트",
}
# per-mode agent policy: which agents are on; the other mode-bound agents are parked in agents-off/
AGENT_POLICY = {
    "coding": {"on": ("implementer", "debugger", "architect"), "off": ()},
    "data": {"on": ("implementer", "debugger"), "off": ("architect",)},
    "document": {"on": ("implementer",), "off": ("debugger", "architect")},
    "research": {"on": (), "off": ("implementer", "debugger", "architect")},
    "design": {"on": ("implementer",), "off": ("debugger", "architect")},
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
    "picked": "직접 고른 항목이라 켭니다",
    "not install-ready (unofficial or no claude CLI)": "공식 플러그인이 아니거나 claude CLI가 없어 설치하지 않습니다",
}


def plugin_protected(pid):
    """The workbench plugin carries the safety hooks: never turned off by a mode or by Default."""
    return isinstance(pid, str) and pid.split("@")[0].casefold() == "workbench"


def switchable(pid, have):
    """User-scope plugins, and claude.ai @synced ones (`plugin disable x@synced --scope user` writes enabledPlugins)."""
    return have.get("scope") == "user" or pid.endswith("@synced")


def official_id(pid):
    return isinstance(pid, str) and "@" in pid and pid.rsplit("@", 1)[1] in OFFICIAL_MARKETPLACES


def removable(pid, info):
    """Only a plugin a mode itself installed may be uninstalled (enabledBefore: false proves nothing)."""
    return (info.get("installedByMode") is True and official_id(pid) and not plugin_protected(pid)
            and not pid.endswith(("@builtin", "@inline", "@synced")))


def user_installed(state, pid):
    return pid in state and state[pid]["scope"] == "user"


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
           "install": "공식 마켓플레이스 플러그인이 아니라 자동 설치하지 않습니다. 직접 확인한 뒤 /plugin 메뉴에서 설치하세요.",
           "synced": "로컬 비활성 완료 · 앱 화면은 claude.ai 계정 항목이라 앱/웹에서 해제 필요"},
    "en": {"scope": "This plugin is not user scope, so it is left alone. Turn it on or off yourself in the /plugin menu.",
           "auth": "A login is needed. Open settings (/mcp or claude.ai settings) and click '%s' to sign in.",
           "web": "Only claude.ai web settings can change this. Switch '%s' on or off there yourself.",
           "connector": "Connector '%s' must be switched back in claude.ai settings or the /mcp menu.",
           "install": "Not from an official marketplace, so it is not installed automatically. Review it and install it yourself in the /plugin menu.",
           "synced": "Disabled locally · the app lists it as a claude.ai account item, so turn it off in the app or on the web"},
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


def run_claude(prefix, args, timeout=60, env=None):
    try:
        done = subprocess.run(prefix + args, capture_output=True, timeout=timeout, stdin=subprocess.DEVNULL, env=env)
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
        data = data.get("plugins", data.get("installed"))
    # an unknown shape is not "nothing installed": that would drop every record
    if not isinstance(data, list) or not all(
            isinstance(i, dict) and isinstance(i.get("id") or i.get("name"), str) for i in data):
        return None, "claude plugin list gave an unknown format"
    state = {}
    for item in data:
        if item.get("id") or item.get("name"):
            if user_installed(state, item.get("id") or item.get("name")):
                continue  # also listed for a project: the user-scope entry is the one changed here
            state[item.get("id") or item.get("name")] = {
                "scope": item.get("scope") or "user", "enabled": bool(item.get("enabled", True)),
                "description": (str(item.get("description") or "") or manifest_description(item.get("installPath")))[:200]}
    return state, None


def op_argv(action, pid):
    return [action, pid, "--scope", "user"] + (["--keep-data"] if action == "uninstall" else [])


def plugin_call(prefix, action, pid):
    code, out = run_claude(prefix, ["plugin", *op_argv(action, pid), "--json"])
    if code != 0:
        return False
    try:
        return json.loads(out).get("outcome") == "ok"
    except (ValueError, AttributeError):
        return bool(re.search(r'"outcome"\s*:\s*"ok"', out))


def resolve_ops(wanted, dry, lang="en", want=None):
    """wanted = [(action, id)] with action enable|disable|install|uninstall -> what really has to run.
    want = {id: enabled} for installs that must end in a given state (undo of an uninstall)."""
    want = want or {}
    out = {"ops": [], "unchanged": [], "manual_only": [], "failed": [], "prefix": None}
    valid = []
    for action, pid in wanted:
        if action not in ("enable", "disable", "install", "uninstall") or not isinstance(pid, str) or not PLUGIN_ID.fullmatch(pid):
            out["failed"].append({"id": str(pid)[:80], "reason": "invalid plugin id or action"})
        elif action in ("disable", "uninstall") and plugin_protected(pid):
            out["unchanged"].append({"id": pid, "reason": "protected (safety hooks)"})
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
    out["prefix"], out["state"] = prefix, state
    for action, pid in valid:
        have = state.get(pid)
        # undo of an uninstall brings the user-scope copy back even when a project or local copy is listed
        if have is None or (action == "install" and pid in want and not user_installed(state, pid)):
            if action == "install":
                out["ops"].append({"action": action, "id": pid, "enabledBefore": False, "want": want.get(pid, True)})
            else:
                out["unchanged"].append({"id": pid, "reason": "not installed"})
        elif not switchable(pid, have):
            out["manual_only"].append({"kind": "plugin", "id": pid, "name": pid, "instruction": TEXT[lang]["scope"]})
        elif action == "uninstall":
            out["ops"].append({"action": action, "id": pid, "enabledBefore": have["enabled"]})
        elif action == "install" and have["enabled"] != want.get(pid, have["enabled"]):
            out["ops"].append({"action": "enable" if want[pid] else "disable", "id": pid, "enabledBefore": have["enabled"]})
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
            if op["action"] == "install" and not op.get("want", True):  # it was installed but off
                plugin_call(prefix, "disable", op["id"])  # checked below
            continue
        if op["action"] == "uninstall":  # a first call that timed out may still have removed it
            state, _ = plugin_state(prefix)
            if state is not None and not user_installed(state, op["id"]):
                done.append(op)
                continue
        failed.append({"id": op["id"], "reason": "%s failed twice" % op["action"]})
    if done or any(op["action"] == "install" for op in resolved["ops"]):
        state, _ = plugin_state(prefix)
        resolved["after"] = state
        for op in list(done):
            if state is None:  # unknown is not "unchanged": keep the record so undo/Default can restore it
                failed.append({"id": op["id"], "reason": "state unknown after %s" % op["action"]})
                continue
            have = state.get(op["id"])
            if op["action"] == "uninstall":
                wrong = user_installed(state, op["id"])
            else:
                wrong = (have is None or have["enabled"] != op.get("want", op["action"] != "disable")
                         or (op["action"] == "install" and not user_installed(state, op["id"])))
            if wrong:
                done.remove(op)
                failed.append({"id": op["id"], "reason": "state not changed after %s" % op["action"]})
    return done, failed


def installed_now(resolved, done):
    """Ids this run installed, also when a later check failed (they were absent before)."""
    after = resolved.get("after") or {}
    return [o["id"] for o in resolved["ops"] if o["action"] == "install" and (o in done or user_installed(after, o["id"]))]


# -- MCP servers and external skills (the two layers besides plugins and local items)
def redact(value):
    """Output copy with MCP configs (args, url, env, headers can all carry keys) and env/header values hidden;
    the configs themselves stay in the backup file so undo can restore them."""
    if isinstance(value, dict):
        return {k: ("<hidden>" if k == "config" and isinstance(v, dict)
                    else {kk: "<hidden>" for kk in v} if k in SECRET_KEYS and isinstance(v, dict)
                    else "<hidden>" if k in SECRET_KEYS else redact(v)) for k, v in value.items()}
    if isinstance(value, list):
        return [redact(v) for v in value]
    return value


def managed_file(store):
    return store.root / "workbench-state" / "managed.json"


def load_managed(store):
    """{"mcp": {name: {modes}}, "skills": {name: {source, modes}}, "plugins": {id: {enabledBefore, installedByMode?, installedAt?}}}.
    An unreadable file counts as empty: then nothing looks mode-added, so nothing is removed."""
    try:
        data = json.loads(managed_file(store).read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        data = {}
    out = {"version": 1}
    for key in ("mcp", "skills", "plugins"):
        part = data.get(key) if isinstance(data, dict) else None
        out[key] = {k: v for k, v in part.items() if isinstance(k, str) and isinstance(v, dict)} if isinstance(part, dict) else {}
        for v in out[key].values():
            if not isinstance(v.get("modes", []), list):
                v["modes"] = []
    return out


def save_managed(store, managed):
    store.write(managed_file(store), json.dumps(managed, indent=2, ensure_ascii=False) + "\n")


def installed_at(store, pid):
    """When the user-scope copy was installed (plugins/installed_plugins.json), or None if that cannot be read."""
    try:
        data = json.loads((store.root / "plugins" / "installed_plugins.json").read_text(encoding="utf-8-sig"))
        for entry in data["plugins"][pid]:
            if entry.get("scope") == "user" and isinstance(entry.get("installedAt"), str):
                return entry["installedAt"] or None
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        pass
    return None


def drop_stale(store, managed, state):
    """Forget installs that are no longer provably the modes' own: the user-scope copy is gone, or it was installed
    at another time (the user removed it and installed it again). Such a plugin is never uninstalled."""
    stale = []
    for pid, info in managed["plugins"].items():
        if info.get("installedByMode"):
            at = installed_at(store, pid)
            if not user_installed(state, pid) or at is None or at != info.get("installedAt"):
                stale.append(pid)
    for pid in stale:
        del managed["plugins"][pid]
    if stale:
        save_managed(store, managed)  # writes nothing on a dry run


def pending_file(store):
    return store.root / "workbench-state" / "mcp-pending.json"


def clear_pending(store, args=None):
    """Drop the MCP configs waiting for apply-plan (after an apply, a Cancel or a new plan)."""
    path = pending_file(store)
    found = path.is_file()
    if found and not store.dry:
        path.unlink()
    return {"cleared": found and not store.dry, "found": found}, 0


def load_pending(store):
    try:
        data = json.loads(pending_file(store).read_text(encoding="utf-8-sig"))
        return {k: v for k, v in data.items() if isinstance(k, str) and isinstance(v, dict)} if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def mcp_file(store):
    """User MCP servers live in .claude.json: inside CLAUDE_CONFIG_DIR when one is used, else ~/.claude.json."""
    home_dir = Path.home() / ".claude"
    default = os.path.normcase(os.path.realpath(str(home_dir)))
    if os.environ.get("CLAUDE_CONFIG_DIR") or os.path.normcase(os.path.realpath(str(store.root))) != default:
        return store.root / ".claude.json"
    return Path.home() / ".claude.json"


def cli_env(store):
    """The CLI must edit the same .claude.json that is read here."""
    if mcp_file(store).parent == store.root:
        return dict(os.environ, CLAUDE_CONFIG_DIR=str(store.root))
    return None


def mcp_servers(store):
    """-> ({name: config}, None) or (None, why)."""
    path = mcp_file(store)
    if not path.exists():
        return {}, None
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return None, "%s is unreadable" % path.name
    servers = data.get("mcpServers") if isinstance(data, dict) else None
    return (dict(servers) if isinstance(servers, dict) else {}), None


def valid_server_name(name):
    return isinstance(name, str) and bool(SERVER_NAME.fullmatch(name))


def valid_mcp_config(config):
    if not isinstance(config, dict) or len(json.dumps(config)) > 20000:
        return False
    if config.get("type", "stdio") not in ("stdio", "sse", "http"):
        return False
    return isinstance(config.get("command"), str) or isinstance(config.get("url"), str)


def which_program(name):
    """Like which_claude for any name (never the current folder)."""
    here = os.path.normcase(os.path.abspath(os.getcwd()))
    for entry in os.environ.get("PATH", "").split(os.pathsep):
        if not entry or os.path.normcase(os.path.abspath(entry)) == here:
            continue
        for ext in (".exe", "") if os.name == "nt" else ("",):
            found = os.path.join(entry, name + ext)
            if os.path.isfile(found) and os.access(found, os.X_OK):
                return found
    return None


def direct_prefix(prefix):
    """A .cmd/.bat claude runs through cmd.exe, which can mangle or act on & % ^ " in a JSON argument.
    -> the wrapper's real program (an .exe, or node + a .js) read from the npm shim, or None (refuse)."""
    if not prefix or not prefix[0].casefold().endswith((".cmd", ".bat")):
        return prefix
    if len(prefix) != 1:
        return None
    shim = Path(prefix[0])
    try:
        text = shim.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    for match in re.finditer(r'"%(?:dp0|~dp0)%\\?([^"%&|<>^]+)"', text, re.I):
        target = (shim.parent / match.group(1).replace("\\", "/")).resolve()
        if not target.is_file():
            continue
        if target.suffix.casefold() == ".exe" and target.stem.casefold() not in ("node", "cmd"):
            return [str(target)]
        if target.suffix.casefold() in (".js", ".cjs", ".mjs"):
            node = shim.parent / "node.exe"
            node = str(node) if node.is_file() else which_program("node")
            return [node, str(target)] if node else None
    return None


def mcp_do(store, prefix, name, action, config=None):
    """add (config) or remove one user MCP server; True = changed, False = already so; Bad on failure.
    A server the modes did not add is never removed or replaced."""
    if not valid_server_name(name):
        raise Bad("invalid MCP server name")
    servers, why = mcp_servers(store)
    if servers is None:
        raise Bad(why)
    managed = name in load_managed(store)["mcp"]
    if action == "add":
        if name in servers:
            if managed:
                return False
            raise Bad("a server not added by modes already uses this name; left alone")
        if not valid_mcp_config(config):
            raise Bad("no valid config for this server")
        argv = ["mcp", "add-json", "--scope", "user", name, json.dumps(config, separators=(",", ":"))]
        if prefix:
            prefix = direct_prefix(prefix)
            if prefix is None:
                raise Bad("claude is a .cmd/.bat wrapper whose program was not found; cmd.exe could alter the config, "
                          "so add this server yourself")
    else:
        if name not in servers:  # already gone (also on a retried undo): nothing to do
            return False
        if not managed:
            raise Bad("not added by modes; left alone")
        argv = ["mcp", "remove", "--scope", "user", name]
    if not prefix:
        raise Bad("claude CLI not found")
    for _ in range(2):  # one retry; the CLI output is never shown (it may echo the config)
        if run_claude(prefix, argv, env=cli_env(store))[0] == 0:
            break
    servers, why = mcp_servers(store)
    if servers is None or (name in servers) != (action == "add"):
        raise Bad("state not changed after mcp %s" % action)
    return True


def find_ci(folder, name):
    """The entry of folder whose name equals name ignoring case (Windows and macOS), else None."""
    if not folder.is_dir():
        return None
    for path in folder.iterdir():
        if path.name.casefold() == name.casefold():
            return path
    return None


def check_skill_name(store, name):
    if not isinstance(name, str) or not SKILL_NAME.fullmatch(name) or name.endswith("."):
        raise Bad("invalid skill name")
    if store.is_protected(name):
        raise Bad("protected skill name: %s" % name)


def skill_source(store, text):
    """A folder with SKILL.md inside <claude dir>/plugins/marketplaces, with no links anywhere -> real path."""
    if not isinstance(text, str) or not text.strip() or "\0" in text:
        raise Bad("empty or invalid source")
    path = os.path.abspath(os.path.expanduser(text))
    base = os.path.realpath(str(store.root / "plugins" / "marketplaces"))
    real = os.path.realpath(path)
    junction = getattr(os.path, "isjunction", lambda p: False)
    try:
        inside = os.path.normcase(os.path.commonpath([real, base])) == os.path.normcase(base) and real != base
    except ValueError:
        inside = False
    if not inside:
        raise Bad("source is not inside %s" % base)
    if os.path.islink(path) or junction(path) or not os.path.isfile(os.path.join(real, "SKILL.md")):
        raise Bad("source is a link or has no SKILL.md")
    count = 0
    for folder, dirs, files in os.walk(real):
        for entry in dirs + files:
            full = os.path.join(folder, entry)
            count += 1
            if os.path.islink(full) or junction(full):
                raise Bad("source contains a link: %s" % entry)
        if count > 5000:
            raise Bad("source is too large")
    return real


def ext_do(store, name, action, source=None):
    """add (copy, never overwrite), park (skills -> skills-off) or unpark; True = changed, False = already so."""
    check_skill_name(store, name)
    on_dir, off_dir = store.root / "skills", store.root / "skills-off"
    on, off = find_ci(on_dir, name), find_ci(off_dir, name)
    if action == "add":
        if on is not None or off is not None:
            raise Bad("a skill with this name already exists; never overwritten")
        real = skill_source(store, source)
        if store.dry:
            return True
        on_dir.mkdir(parents=True, exist_ok=True)
        temp = on_dir / (".%s.tmp-%d" % (name, os.getpid()))
        if os.path.lexists(temp):
            raise Bad("temporary folder occupied: %s" % temp)
        shutil.copytree(real, str(temp), symlinks=True)
        try:
            store.move(temp, on_dir / name)
        except (Bad, OSError):
            shutil.rmtree(str(temp), ignore_errors=True)  # only the copy made just now
            raise
        return True
    source_path, target = (on, off_dir / name) if action == "park" else (off, on_dir / name)
    if source_path is None:
        if (off if action == "park" else on) is not None:
            return False
        raise Bad("it is at neither place")
    if (off if action == "park" else on) is not None:
        raise Bad("target occupied: %s" % target)
    if os.path.islink(source_path) or not source_path.is_dir():
        raise Bad("not a regular skill folder")
    store.move(source_path, target.parent / source_path.name)
    return True


def run_layers(store, layers, mode, done_mcp, done_ext, reverse=False):
    """Apply (or reverse) the external-skill and MCP entries; done_* collect what is in effect; -> failed."""
    failed = []
    for op in (reversed(layers["externalSkills"]) if reverse else layers["externalSkills"]):
        action = EXT_REVERSE[op["action"]] if reverse else op["action"]
        try:
            ext_do(store, op["name"], action, op.get("source"))
        except (Bad, OSError) as error:
            failed.append({"name": op["name"], "kind": "external-skill", "reason": str(error)})
            continue
        done_ext.append(op)
        if not reverse and not store.dry:
            managed = load_managed(store)
            info = managed["skills"].setdefault(op["name"], {"modes": []})
            if op.get("source"):
                info["source"] = op["source"]
            if action in ("add", "unpark") and mode and mode not in info["modes"]:
                info["modes"].append(mode)
            save_managed(store, managed)
    for op in (reversed(layers["mcp"]) if reverse else layers["mcp"]):
        action = op["action"] if not reverse else ("remove" if op["action"] == "add" else "add")
        try:
            mcp_do(store, layers.get("prefix"), op["name"], action, op.get("config"))
        except (Bad, OSError) as error:
            failed.append({"name": op["name"], "kind": "mcp", "reason": str(error)})
            continue
        done_mcp.append(op)
        if store.dry:
            continue
        managed = load_managed(store)
        if action == "add":
            modes = list(op.get("modes") or [])
            if mode and not reverse and mode not in modes:
                modes.append(mode)
            managed["mcp"][op["name"]] = {"modes": modes}
            pending = load_pending(store)
            if pending.pop(op["name"], None) is not None:
                store.write(pending_file(store), json.dumps(pending, indent=2, ensure_ascii=False) + "\n")
        else:
            managed["mcp"].pop(op["name"], None)
        save_managed(store, managed)
    return failed


def folder_names(store, folder, agents=False):
    base, out = store.root / folder, []
    for path in sorted(base.iterdir()) if base.is_dir() else []:
        if path.name.startswith("."):
            continue
        if agents and path.name.casefold().endswith(".md") and path.is_file():
            out.append(path.name)
        elif not agents and path.is_dir():
            out.append(path.name)
    return out


def snapshot(store, plugins=None):
    """What is on now in the 4 layers (names only, no configs), read from disk and the CLI."""
    why = None
    if plugins is None:
        plugins, why = plugin_state(claude_argv())
    servers, mcp_why = mcp_servers(store)
    external = {n.casefold() for n in load_managed(store)["skills"]}
    on = folder_names(store, "skills")
    errors = {k: v for k, v in (("plugins", why), ("mcp", mcp_why)) if v}
    return {"plugins": None if plugins is None else sorted(i for i, h in plugins.items() if h.get("enabled")),
            "installed": None if plugins is None else sorted(i for i in plugins if user_installed(plugins, i)),
            "mcp": None if servers is None else sorted(servers),
            "externalSkills": sorted(n for n in on if n.casefold() in external),
            "local": sorted(["skills/" + n for n in on if n.casefold() not in external]
                            + ["agents/" + n for n in folder_names(store, "agents", agents=True)]),
            "syncedOff": sorted(i for i, h in (plugins or {}).items() if i.endswith("@synced") and not h.get("enabled")),
            "errors": errors}


def compare(before, after):
    rows, text = [], []
    for key in LAYERS:
        a, b = (before or {}).get(key), after.get(key)
        row = {"layer": key, "before": a, "after": b}
        if isinstance(a, list) and isinstance(b, list):
            row["added"], row["removed"] = sorted(set(b) - set(a)), sorted(set(a) - set(b))
            change = ", ".join(["+" + x for x in row["added"]] + ["-" + x for x in row["removed"]]) or "no change"
            text.append("%s: %d -> %d (%s)" % (key, len(a), len(b), change))
        else:
            side = lambda v, src: "%d" % len(v) if isinstance(v, list) else "unknown (%s)" % (
                (src or {}).get("errors", {}).get(key) or "not recorded")
            text.append("%s: %s -> %s" % (key, side(a, before), side(b, after)))
        rows.append(row)
    return rows, text


def expected_problems(store, backup, snap, reverse=False):
    """Recorded changes that are not in effect (reverse: not undone)."""
    problems = []
    if backup is None:
        return problems
    for key, label in (("plugins", "plugin"), ("mcp", "MCP")):
        if snap[key] is None and backup.get(key):
            problems.append("%s state unknown: %s" % (label, snap["errors"].get(key) or "not read"))
    if snap["plugins"] is not None:
        for e in backup.get("plugins", []):
            if e.get("uninstalled") and (e["id"] in snap["installed"]) != reverse:
                problems.append("plugin %s is %s" % (e["id"], "not installed" if reverse else "still installed"))
            if e.get("uninstalled") and not reverse:
                continue
            want = bool(e.get("enabledBefore") if reverse else e.get("enabledAfter", not e.get("enabledBefore")))
            if (e["id"] in snap["plugins"]) != want and not (reverse and not want and plugin_protected(e["id"])):
                problems.append("plugin %s is %s" % (e["id"], "off" if want else "on"))
    if snap["mcp"] is not None:
        for e in backup.get("mcp", []):
            want = (e["action"] == "add") != reverse
            if (e["name"] in snap["mcp"]) != want:
                problems.append("MCP server %s is %s" % (e["name"], "missing" if want else "still there"))
    for e in backup.get("externalSkills", []):
        want = (EXT_REVERSE[e["action"]] if reverse else e["action"]) in ("add", "unpark")
        if (find_ci(store.root / "skills", e["name"]) is not None) != want:
            problems.append("external skill %s is %s" % (e["name"], "off" if want else "still on"))
    for e in backup.get("skillMoves", []):
        try:
            source, target = store.pair(e)
        except Bad:
            continue
        if reverse:
            source, target = target, source
        if not os.path.lexists(target):
            problems.append("%s is not at %s" % (e["name"], target.parent.name))
    return problems


def leftovers(store, snap):
    """After Default nothing the modes added may be left, whatever the backup says (it drops failed changes)."""
    managed = load_managed(store)
    plugins = [pid for pid, info in sorted(managed["plugins"].items())
               if removable(pid, info) and installed_at(store, pid) in (None, info.get("installedAt"))]
    problems = []
    for key, label, names in (("plugins", "plugin", plugins), ("mcp", "MCP", managed["mcp"])):
        if snap[key] is None and names:
            problems.append("%s state unknown: %s" % (label, snap["errors"].get(key) or "not read"))
    problems += ["plugin %s is still installed" % pid for pid in plugins if pid in (snap["installed"] or [])]
    problems += ["MCP server %s is still there" % name for name in sorted(managed["mcp"]) if name in (snap["mcp"] or [])]
    return problems + ["external skill %s is still on" % name for name in sorted(managed["skills"])
                       if find_ci(store.root / "skills", name) is not None]


def app_listing(names):
    """{name: manifest path} for plugins the desktop app's account manifests list. Those files are only read."""
    base = os.environ.get("WORKBENCH_APP_DATA") or (
        os.path.join(os.environ["LOCALAPPDATA"], "Claude-Data") if os.environ.get("LOCALAPPDATA") else None)
    found = {}
    for path in sorted(Path(base).glob("*/rpm/*/*/manifest.json")) if base else []:
        try:
            items = json.loads(path.read_text(encoding="utf-8-sig"))["plugins"]
            keys = {str(item.get(k)).casefold() for item in items for k in ("id", "name", "displayName")}
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            continue
        found.update({n: str(path) for n in names if n.casefold() in keys})
    return found


def synced_manual(ids, lang):
    """A local disable never clears the claude.ai account entry, so each one still needs a click."""
    listed = app_listing([i.rsplit("@", 1)[0] for i in ids]) if ids else {}
    out = []
    for pid in ids:
        item = {"kind": "plugin", "id": pid, "name": pid, "instruction": TEXT[lang]["synced"]}
        proof = listed.get(pid.rsplit("@", 1)[0])
        out.append(dict(item, appManifest=proof) if proof else item)
    return out


def verify_block(store, before, backup, reverse=False, plugins=None, lang="en", fresh=False):
    after = snapshot(store, plugins)
    rows, text = compare(before, after)
    problems = expected_problems(store, backup, after, reverse)
    if fresh:
        problems += [p for p in leftovers(store, after) if p not in problems]
    manual = synced_manual(after["syncedOff"], lang)
    text += ["%s: %s" % (m["id"], m["instruction"]) for m in manual]
    return {"layers": rows, "text": text, "problems": problems, "manual_only": manual, "ok": not problems}


def verify(store, args):
    store.promote()
    backup = None
    try:
        backup = store.load_current()
    except Bad:
        pass
    fresh = bool((backup or {}).get("fresh")) or (store.mode() or "").split("\n")[0] == "default"
    block = verify_block(store, (backup or {}).get("snapshotBefore"), backup, lang=lang_of(args), fresh=fresh)
    block["mode"] = store.mode()
    block["backup"] = (backup or {}).get("createdAt")
    return block, 0 if block["ok"] else 1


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


def plan_layers(store, mode, extra, plan, pending):
    """MCP servers and external skills: add what the pick wants, park managed ones this mode does not want."""
    managed = load_managed(store)
    extra = extra if isinstance(extra, dict) else {}
    picked_mcp, picked_skills = isinstance(extra.get("mcp"), list), isinstance(extra.get("skills"), list)
    wanted_mcp = {}
    for e in extra.get("mcp") or []:
        name = e.get("name") if isinstance(e, dict) else None
        if valid_server_name(name) and valid_mcp_config(e.get("config")):
            wanted_mcp[name] = e
        else:
            plan["keep"].append({"kind": "mcp", "id": str(name)[:64], "name": str(name)[:64], "description": "",
                                 "reason": "invalid MCP entry, skipped"})
    servers, why = mcp_servers(store)
    if servers is None:
        plan["mcp"] = "skipped: %s" % why
        wanted_mcp, servers = {}, {}
    for name, e in sorted(wanted_mcp.items()):
        entry = {"kind": "mcp", "id": name, "name": name, "description": str(e.get("description") or "")[:120]}
        if name in servers:
            plan["keep"].append(dict(entry, reason="already on" if name in managed["mcp"]
                                     else "a server you added has this name; left alone"))
        else:
            plan["auto_enable"].append(dict(entry, action="add", reason="serves %s" % mode))
            pending[name] = e["config"]
    for name, info in sorted(managed["mcp"].items()):
        if name in servers and name not in wanted_mcp:
            entry = {"kind": "mcp", "id": name, "name": name, "description": ""}
            if mode in info.get("modes", []) and not picked_mcp:  # a pick that leaves it out turns it off
                plan["keep"].append(dict(entry, reason="serves %s" % mode))
            else:
                plan["auto_disable"].append(dict(entry, action="remove", reason="serves other modes only"))
    on_dir, off_dir = store.root / "skills", store.root / "skills-off"
    wanted_ext = set()
    for e in extra.get("skills") or []:
        name = e.get("name") if isinstance(e, dict) else None
        entry = {"kind": "external-skill", "id": str(name)[:64], "name": str(name)[:64],
                 "description": str((e or {}).get("description") or "")[:120] if isinstance(e, dict) else ""}
        try:
            check_skill_name(store, name)
            source = skill_source(store, e.get("source"))
        except Bad as error:
            plan["keep"].append(dict(entry, reason="not added: %s" % error))
            continue
        wanted_ext.add(name.casefold())
        on, off = find_ci(on_dir, name), find_ci(off_dir, name)
        if name in managed["skills"]:
            if on is not None:
                plan["keep"].append(dict(entry, reason="already on"))
            elif off is not None:
                plan["auto_enable"].append(dict(entry, action="unpark", reason="serves %s" % mode))
            else:
                plan["auto_enable"].append(dict(entry, action="add", source=source, reason="serves %s" % mode))
        elif on is not None or off is not None:
            plan["keep"].append(dict(entry, reason="a local skill already has this name; left alone"))
        else:
            plan["auto_enable"].append(dict(entry, action="add", source=source, reason="serves %s" % mode))
    for name, info in sorted(managed["skills"].items()):
        if name.casefold() in wanted_ext:
            continue
        on, off = find_ci(on_dir, name), find_ci(off_dir, name)
        entry = {"kind": "external-skill", "id": name, "name": name, "description": ""}
        if mode in info.get("modes", []) and not picked_skills:
            if on is None and off is not None:
                plan["auto_enable"].append(dict(entry, action="unpark", reason="serves %s" % mode))
        elif on is not None and off is None:
            plan["auto_disable"].append(dict(entry, action="park", reason="serves other modes only"))


def plan_core(store, mode, lang, project_dir, extra, pending=None):
    ptext = project_text(project_dir)
    plan = {"mode": mode, "lang": lang, "modeBefore": store.mode(), "auto_enable": [], "auto_disable": [], "keep": [],
            "manual_only": [], "plugins": "ok", "mcp": "ok"}
    bucket = {"enable": plan["auto_enable"], "disable": plan["auto_disable"], "keep": plan["keep"]}
    external = {n.casefold() for n in load_managed(store)["skills"]}
    for item in scan_local(store):
        if item["kind"] == "skill" and item["id"].casefold() in external:
            continue  # external skills are their own layer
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
        decision, reason = judge(mode, pid, have["description"], have["enabled"], plugin_protected(pid),
                                 referenced(pid.split("@")[0], ptext))
        entry = {"kind": "plugin", "id": pid, "name": pid, "description": have["description"][:120], "reason": reason}
        if decision != "keep" and not switchable(pid, have):
            plan["manual_only"].append(dict(entry, instruction=TEXT[lang]["scope"]))
        elif decision == "keep":
            bucket["keep"].append(entry)
        else:
            bucket[decision].append(dict(entry, action=decision))
    for extra_item in (extra.get("install") or []) if isinstance(extra, dict) else []:
        pid = extra_item.get("id") if isinstance(extra_item, dict) else None
        if not isinstance(pid, str) or not PLUGIN_ID.fullmatch(pid):
            continue
        if pid in state:  # installed: a pick turns it on
            have = state[pid]
            if have["enabled"]:  # a pick is never disabled
                dropped = [e for e in plan["auto_disable"] + plan["manual_only"] if (e["kind"], e["id"]) == ("plugin", pid)]
                for key in ("auto_disable", "manual_only"):
                    plan[key] = [e for e in plan[key] if (e["kind"], e["id"]) != ("plugin", pid)]
                if dropped:
                    plan["keep"].append({"kind": "plugin", "id": pid, "name": pid,
                                         "description": have["description"][:120], "reason": "picked"})
                continue
            if any(e["id"] == pid for e in plan["auto_enable"] + plan["manual_only"]):
                continue
            plan["keep"] = [e for e in plan["keep"] if (e["kind"], e["id"]) != ("plugin", pid)]
            entry = {"kind": "plugin", "id": pid, "name": pid, "description": have["description"][:120], "reason": "picked"}
            if switchable(pid, have):
                plan["auto_enable"].append(dict(entry, action="enable"))
            else:
                plan["manual_only"].append(dict(entry, instruction=TEXT[lang]["scope"]))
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
    plan_layers(store, mode, extra, plan, {} if pending is None else pending)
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
    pending = {}
    plan = plan_core(store, mode, lang_of(args), args.project_dir or os.getcwd(), extra, pending)
    # MCP configs stay out of the plan (and stdout); apply-plan reads them here. A new plan replaces older ones.
    if pending:
        store.write(pending_file(store), json.dumps(pending, indent=2, ensure_ascii=False) + "\n")
    else:
        clear_pending(store, args)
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


def planned(plan, layers=None):
    """-> moves, plugin wants, bad; MCP and external-skill entries go to layers {"mcp": [...], "externalSkills": [...]}."""
    moves, plugins, bad = [], [], []
    layers = {"mcp": [], "externalSkills": []} if layers is None else layers
    allowed = {("mcp", False): ("add",), ("mcp", True): ("remove",),
               ("external-skill", False): ("add", "unpark"), ("external-skill", True): ("park",)}
    for key, to_off in (("auto_enable", False), ("auto_disable", True)):
        for entry in plan.get(key) or []:
            if not isinstance(entry, dict) or not isinstance(entry.get("id"), str):
                bad.append({"id": "?", "reason": "malformed entry"})
                continue
            kind, ident = entry.get("kind"), entry["id"]
            if kind in ("mcp", "external-skill"):
                if entry.get("action") not in allowed[(kind, to_off)]:
                    bad.append({"id": ident, "reason": "%s action not allowed here: %s" % (kind, entry.get("action"))})
                else:
                    layers["mcp" if kind == "mcp" else "externalSkills"].append(
                        {"name": ident, "action": entry["action"], "source": entry.get("source")})
            elif kind in ("skill", "agent"):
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


def resolve_layers(store, wants, dry):
    """Plan wants -> ops that really have to run (configs from mcp-pending.json, or from disk for removals)."""
    out = {"mcp": [], "externalSkills": [], "failed": [], "unchanged": [], "conflicts": [], "prefix": None}
    managed = load_managed(store)
    servers, why = mcp_servers(store)
    pending = load_pending(store)
    for w in wants["mcp"]:
        name = w["name"]
        if not valid_server_name(name):
            out["failed"].append({"name": str(name)[:64], "kind": "mcp", "reason": "invalid MCP server name"})
        elif servers is None:
            out["failed"].append({"name": name, "kind": "mcp", "reason": why})
        elif w["action"] == "add":
            if name in servers and name in managed["mcp"]:
                out["unchanged"].append({"id": name, "kind": "mcp", "reason": "already so"})
            elif name in servers:
                out["conflicts"].append({"name": name, "reason": "a server not added by modes already uses this name; left alone"})
            elif not valid_mcp_config(pending.get(name)):
                out["failed"].append({"name": name, "kind": "mcp", "reason": "no config for this server; run plan-mode with it again"})
            else:
                out["mcp"].append({"name": name, "action": "add", "config": pending[name], "modes": []})
        elif name not in managed["mcp"]:
            out["failed"].append({"name": name, "kind": "mcp", "reason": "not added by modes; left alone"})
        elif name not in servers:
            out["unchanged"].append({"id": name, "kind": "mcp", "reason": "already so"})
        else:
            out["mcp"].append({"name": name, "action": "remove", "config": servers[name],
                               "modes": list(managed["mcp"][name].get("modes", []))})
    for w in wants["externalSkills"]:
        name, action = w["name"], w["action"]
        try:
            check_skill_name(store, name)
            info = managed["skills"].get(name)
            on, off = find_ci(store.root / "skills", name), find_ci(store.root / "skills-off", name)
            source = None
            if action == "add" and (on is not None or off is not None):
                if info is None:
                    out["conflicts"].append({"name": name, "reason": "a skill with this name already exists; never overwritten"})
                    continue
                action = "unpark"
            if action == "add":
                source = skill_source(store, w.get("source"))
            elif info is None:
                raise Bad("not added by modes; left alone")
            if action != "add" and (on if action == "unpark" else off) is not None:
                out["unchanged"].append({"id": name, "kind": "external-skill", "reason": "already so"})
                continue
            if action != "add" and (off if action == "unpark" else on) is None:
                raise Bad("it is at neither place")
        except Bad as error:
            out["failed"].append({"name": str(name)[:64], "kind": "external-skill", "reason": str(error)})
            continue
        out["externalSkills"].append({"name": name, "action": action, "source": source or (info or {}).get("source"),
                                      "modes": list((info or {}).get("modes", []))})
    if out["mcp"] and not dry:
        out["prefix"] = claude_argv()
        if not out["prefix"]:
            out["failed"] += [{"name": o["name"], "kind": "mcp", "reason": "claude CLI not found"} for o in out["mcp"]]
            out["mcp"] = []
    return out


def move_entries(store, moves):
    out = []
    for kind, ident, to_off in moves:
        on, off = FOLDERS[0 if kind == "skill" else 1]
        name = item_name(kind, ident)
        a, b = (on, off) if to_off else (off, on)
        out.append({"name": name, "from": str(store.root / a / name), "to": str(store.root / b / name)})
    return out


def trim_backup(store, done, done_mcp=(), done_ext=()):
    """Keep in the backup only the plugin, MCP and external-skill changes that really happened."""
    ids = {o["id"] for o in done}
    keep_mcp = {(o["name"], o["action"]) for o in done_mcp}
    keep_ext = {(o["name"], o["action"]) for o in done_ext}
    try:
        data = store.read(store.current)
        data["plugins"] = [e for e in data.get("plugins", []) if e.get("id") in ids]
        data["mcp"] = [e for e in data.get("mcp", []) if (e["name"], e["action"]) in keep_mcp]
        data["externalSkills"] = [e for e in data.get("externalSkills", []) if (e["name"], e["action"]) in keep_ext]
        store.write(store.current, json.dumps(data, indent=2, ensure_ascii=False) + "\n")
    except (Bad, OSError):
        pass


def no_layers():
    return {"mcp": [], "externalSkills": [], "failed": [], "unchanged": [], "conflicts": [], "prefix": None}


def layer_out(ops):
    return [{"name": o["name"], "action": o["action"]} for o in ops]


def apply_batch(store, backup_moves, plugin_resolved, mode, mode_text, mode_before, clear_cache=False, lang="en",
                layers=None, fresh=False):
    """Shared by apply-plan and reset-exec: backup first (atomic), then moves, plugins, external skills, MCP, verify."""
    layers = layers or no_layers()
    before = None if store.dry else snapshot(store, plugin_resolved.get("state"))
    records = load_managed(store)["plugins"]
    data = {"modeBefore": mode_before, "plugins": [
        dict({"id": o["id"], "enabledBefore": o["enabledBefore"], "enabledAfter": o["action"] not in ("disable", "uninstall")},
             **({"uninstalled": True, "managed": records.get(o["id"])} if o["action"] == "uninstall" else {}))
        for o in plugin_resolved["ops"]], "connectors": [], "skillMoves": backup_moves,
        "mcp": layers["mcp"], "externalSkills": layers["externalSkills"]}
    if fresh:
        data["fresh"] = True
    if before is not None:
        data["snapshotBefore"] = before
    pushed = push_core(store, data, mode)[0]
    out = {"rejected": pushed["rejected"], "unchanged_moves": pushed.get("unchanged", []), "written": pushed["written"],
           "moved": [], "plugins": [], "mcp": [], "externalSkills": []}
    conflicts = [{"name": r["name"], "reason": r["reason"]} for r in pushed["rejected"]] + list(layers["conflicts"])
    failed = list(plugin_resolved["failed"]) + list(layers["failed"])
    out["conflicts"], out["failed"] = conflicts, failed
    if store.dry:
        out["wouldMove"] = [m["name"] for m in pushed["backup"]["skillMoves"]] if "backup" in pushed else []
        out["wouldRun"] = [op_argv(o["action"], o["id"]) for o in plugin_resolved["ops"]] + [
            ["mcp", "add-json" if o["action"] == "add" else "remove", "--scope", "user", o["name"]] for o in layers["mcp"]]
        out["wouldChangeSkills"] = layer_out(layers["externalSkills"])
        return out
    if not pushed["written"]:
        return out
    clear_mode(store, None)
    moved = run_moves(store, False)[0]
    out["moved"] = moved["moved"]
    failed += [{"name": f["name"], "reason": f["reason"]} for f in moved["failed"]]
    done, done_mcp, done_ext = [], [], []
    try:
        done, bad = run_ops(plugin_resolved, done)
        failed += bad
        installed = installed_now(plugin_resolved, done)
        gone = {o["id"] for o in done if o["action"] == "uninstall"} - {f["id"] for f in bad}
        if gone:
            managed = load_managed(store)
            for pid in gone:
                managed["plugins"].pop(pid, None)
            save_managed(store, managed)
        if mode and (done or installed):  # the state before modes first touched a plugin; Default goes back to it
            managed = load_managed(store)
            for op in done:
                managed["plugins"].setdefault(op["id"], {"enabledBefore": bool(op["enabledBefore"])})
            for pid in installed:
                managed["plugins"][pid] = {"enabledBefore": False, "installedByMode": True,
                                           "installedAt": installed_at(store, pid)}
            save_managed(store, managed)
        failed += run_layers(store, layers, mode, done_mcp, done_ext)
    finally:  # keep only changes that really happened (also when interrupted), so undo stays exact
        trim_backup(store, done, done_mcp, done_ext)
    out["plugins"] = [{"id": o["id"], "action": o["action"]} for o in done]
    out["mcp"], out["externalSkills"] = layer_out(done_mcp), layer_out(done_ext)
    if mode_text:
        store.write(store.mode_file, mode_text + "\n")
        out["mode"] = mode_text
    try:
        backup = store.read(store.current)
    except Bad:
        backup = None
    out["verify"] = verify_block(store, before, backup, plugins=plugin_resolved.get("after") or (
        plugin_resolved.get("state") if not done else None), lang=lang, fresh=fresh)
    return out


def apply_plan(store, args):
    plan = read_plan(args)
    mode = plan.get("mode") or args.value
    if mode not in WORK_MODES:
        raise Bad("plan mode must be one of %s" % ", ".join(WORK_MODES))
    lang = lang_of(args) if args.lang else (plan.get("lang") if plan.get("lang") in ("ko", "en") else "en")
    if "modeBefore" in plan and plan["modeBefore"] != store.mode():
        raise Bad("the plan is stale: the mode changed since it was made. Run plan-mode again and apply the new plan.")
    wants = {"mcp": [], "externalSkills": []}
    moves, plugins, bad = planned(plan, wants)
    resolved = resolve_ops(plugins, store.dry, lang)
    resolved["failed"] += bad
    managed = load_managed(store)
    if not store.dry and any(info.get("installedByMode") for info in managed["plugins"].values()):
        state = resolved["state"] if "state" in resolved else plugin_state(claude_argv())[0]
        if state is not None:
            drop_stale(store, managed, state)
    layers = resolve_layers(store, wants, store.dry)
    store.promote()
    out = apply_batch(store, move_entries(store, moves), resolved, mode, str(plan.get("mode_text") or mode), store.mode(),
                      lang=lang, layers=layers)
    clear_pending(store)  # used or not, configs never outlive the plan (no-op on a dry run)
    out.update({"dryRun": store.dry, "unchanged": resolved["unchanged"] + layers["unchanged"],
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
    entries = [e for e in backup["plugins"] if isinstance(e["id"], str)]
    wanted = [("install" if e.get("uninstalled") else "enable" if e.get("enabledBefore") else "disable", e["id"]) for e in entries]
    resolved = resolve_ops(wanted, store.dry, lang_of(args),
                           {e["id"]: bool(e.get("enabledBefore")) for e in entries if e.get("uninstalled")})
    layers = dict(no_layers(), mcp=list(backup.get("mcp", [])), externalSkills=list(backup.get("externalSkills", [])))
    before = None if store.dry else snapshot(store, resolved.get("state"))
    moved = run_moves(store, True)[0]
    failed = list(resolved["failed"]) + [{"name": f["name"], "reason": f["reason"]} for f in moved["failed"]]
    out = {"createdAt": backup.get("createdAt"), "older": len(store.numbered()), "moved": moved["moved"],
           "unchanged": moved["unchanged"] + resolved["unchanged"], "plugins": [], "mcp": [], "externalSkills": [],
           "dryRun": store.dry,
           "manual_only": resolved["manual_only"] + [
               {"kind": "connector", "id": str(c["name"]), "name": str(c["name"]), "instruction": TEXT[lang_of(args)]["connector"] % c["name"]}
               for c in backup["connectors"]]}
    if store.dry:
        out["wouldRun"] = [op_argv(o["action"], o["id"]) for o in resolved["ops"]] + [
            ["mcp", "remove" if o["action"] == "add" else "add-json", "--scope", "user", o["name"]] for o in layers["mcp"]]
        out["wouldChangeSkills"] = [{"name": o["name"], "action": EXT_REVERSE[o["action"]]} for o in layers["externalSkills"]]
    else:
        done, bad = run_ops(resolved)
        back = installed_now(resolved, done)
        if back:  # still the modes' own: the next Default uninstalls them again
            managed = load_managed(store)
            for e in entries:
                if e["id"] in back:
                    managed["plugins"][e["id"]] = dict(e.get("managed") or {"enabledBefore": False}, installedByMode=True,
                                                         installedAt=installed_at(store, e["id"]))
            save_managed(store, managed)
        out["plugins"] = [{"id": o["id"], "action": o["action"]} for o in done]
        failed += bad
        if layers["mcp"]:
            layers["prefix"] = claude_argv()
        done_mcp, done_ext = [], []
        failed += run_layers(store, layers, None, done_mcp, done_ext, reverse=True)
        out["mcp"] = [{"name": o["name"], "action": "remove" if o["action"] == "add" else "add"} for o in done_mcp]
        out["externalSkills"] = [{"name": o["name"], "action": EXT_REVERSE[o["action"]]} for o in done_ext]
        out["verify"] = verify_block(store, before, backup, reverse=True, plugins=resolved.get("after") or (
            resolved.get("state") if not done else None), lang=lang_of(args))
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
    managed = load_managed(store)
    wanted = {e["id"]: "disable" for e in plan["plugins"]}
    for pid, info in sorted(managed["plugins"].items()):  # back to the state before modes first touched it
        wanted[pid] = "enable" if info.get("enabledBefore") else "disable"
    layers = no_layers()
    if getattr(args, "fresh", False):  # Default: like a new install, not like before the modes
        state, why = plugin_state(claude_argv())
        if state is None:
            layers["failed"].append({"name": "plugins", "kind": "plugin", "reason": why})
        wanted = {pid: action for pid, action in wanted.items() if pid.endswith("@builtin")}
        if state is not None:
            drop_stale(store, managed, state)
        for pid, have in sorted((state or {}).items()):
            if have["scope"] == "user" and removable(pid, managed["plugins"].get(pid, {})):  # also when it is off
                wanted[pid] = "uninstall"
                continue
            # built-ins ship with the app, @inline is the mode bar, workbench carries the safety hooks
            if have["enabled"] and not pid.endswith(("@builtin", "@inline")) and not plugin_protected(pid):
                wanted[pid] = "disable"
    resolved = resolve_ops([(action, pid) for pid, action in wanted.items()], store.dry, lang_of(args))
    servers, why = mcp_servers(store)
    if servers is None and managed["mcp"]:
        layers["failed"].append({"name": "mcp", "kind": "mcp", "reason": why})
    for name, info in sorted(managed["mcp"].items()):
        if servers and name in servers and valid_server_name(name):
            layers["mcp"].append({"name": name, "action": "remove", "config": servers[name], "modes": list(info.get("modes", []))})
    for name, info in sorted(managed["skills"].items()):
        on, off = find_ci(store.root / "skills", name), find_ci(store.root / "skills-off", name)
        if on is not None and off is not None:
            layers["conflicts"].append({"name": name, "reason": "on and parked copies both exist"})
        elif on is not None:
            layers["externalSkills"].append({"name": name, "action": "park", "source": info.get("source"),
                                             "modes": list(info.get("modes", []))})
    if layers["mcp"] and not store.dry:
        layers["prefix"] = claude_argv()
    manual = resolved["manual_only"] + [
        {"kind": "connector", "id": str(c["name"]), "name": str(c["name"]), "instruction": TEXT[lang_of(args)]["connector"] % c["name"]}
        for c in plan["connectors"]]
    if not (resolved["ops"] or resolved["failed"] or plan["skillMoves"] or plan["failed"] or layers["mcp"]
            or layers["externalSkills"] or layers["failed"] or store.mode() not in (None, "default") or args.clear_cache):
        return {"baseline": True, "orphans": plan["orphans"], "conflicts": plan["conflicts"] + layers["conflicts"],
                "manual_only": manual}, 0
    out = apply_batch(store, plan["skillMoves"], resolved, None, None, store.mode(), lang=lang_of(args), layers=layers,
                      fresh=getattr(args, "fresh", False))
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
    args.fresh = True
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
        if not store.dry:  # the status line would keep showing the finished task
            (store.root / "workbench-state" / "active-task.json").unlink(missing_ok=True)
    out["dryRun"] = store.dry
    return out, code


def load_render():
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    try:
        import catalog_render
    except ImportError:
        raise Bad("catalog_render.py is missing next to mode_backup.py")
    return catalog_render


CARD_KINDS = {"mcp": ("mcp", "MCP 서버", "MCP server"),
              "external-skill": ("skill", "외부 스킬(마켓플레이스에서 복사)", "External skill (copied from a marketplace)")}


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
                kind = str(entry.get("kind", ""))
                note = str(entry.get("instruction") or reason_text(str(entry.get("reason") or ""), lang))
                if kind in CARD_KINDS:  # the renderer knows skill/agent/plugin/mode; say what the new layers are
                    kind, label = CARD_KINDS[kind][0], CARD_KINDS[kind][1 if lang == "ko" else 2]
                    note = "%s: %s" % (label, note) if note else label
                items.append({"id": str(entry.get("id")), "kind": kind, "name": str(entry.get("name") or entry.get("id")),
                              "description": str(entry.get("description") or ""), "status": status, "note": note})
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
            "reset-to-default": reset_to_default, "verify": verify, "clear-pending": clear_pending,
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
    text = json.dumps(redact(out), indent=2, ensure_ascii=False) + "\n"
    sys.stdout.buffer.write(text.encode("utf-8", "backslashreplace"))  # a lone surrogate stays a JSON escape
    return code


if __name__ == "__main__":
    sys.exit(main())
