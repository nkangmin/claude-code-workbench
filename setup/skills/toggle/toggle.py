#!/usr/bin/env python3
"""Turn single skills, plugins and connectors on or off by name, without changing the work mode.

  toggle.py list [--servers A,B] [--builtin X,Y] [--days 30]   what is on, off (and by whom) and unused
  toggle.py off NAME... [--servers A,B] [--builtin X,Y]
  toggle.py on NAME...
  toggle.py undo                                               reverse the last off or on

NAME may carry its kind: skill:docx, plugin:figma, connector:Slack. --servers: the X of each mcp__X__ tool in the session.
  skill      settings.json skillOverrides "off"; a plugin's skill gets a Skill(plugin:name) deny rule
  plugin     `claude plugin disable|enable`
  connector  permissions.deny mcp__X__*: Claude cannot see or call its tools; the account stays connected
Nothing is deleted. Rules the user wrote are never removed. Output: one JSON value; exit 2 = refused, nothing changed."""
import argparse
import json
import os
import re
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.dont_write_bytecode = True
sys.path[:0] = [str(HERE.parent / "mode-default"), str(HERE.parent / "mode-pick")]
import mode_backup as mb  # noqa: E402
import fast_switch  # noqa: E402

KINDS = ("skill", "plugin", "connector")
KEEP = {"toggle", "mode-default", "mode-pick", "mode-reset", "기본"}  # the way back must stay on
CONNECTORS = "https://claude.ai/customize/connectors"
MAX_LOG = 64 * 1024 * 1024  # bytes of transcripts read for the usage count


class Refused(Exception):
    def __init__(self, text, **more):
        super().__init__(text)
        self.more = more


def words(text):
    return [w.strip() for w in text.split(",") if w.strip()]


def front(path):
    try:
        text = path.read_text(encoding="utf-8", errors="replace")[:4000]
    except OSError:
        return ""
    found = re.match(r"---\r?\n(.*?)\r?\n---", text, re.S)
    about = re.search(r"(?m)^description:\s*(.*(?:\n[ \t]+.*)*)", found[1]) if found else None
    return " ".join(about[1].split()) if about else ""


def skill_folders(root, project):
    """{name: description} of the personal, synced and project skills."""
    out = {}
    for base in (root / "skills", root / "skills" / "synced", Path(project) / ".claude" / "skills"):
        for path in sorted(base.glob("*/SKILL.md")):
            out.setdefault(path.parent.name, front(path))
    return out


def plugins(root, settings):
    """{id: on?} of the installed plugins."""
    table = fast_switch.pick.read_json(root / "plugins" / "installed_plugins.json").get("plugins")
    chosen = settings.get("enabledPlugins")
    chosen = chosen if isinstance(chosen, dict) else {}
    return {ident: chosen.get(ident) is not False for ident in (table if isinstance(table, dict) else {})}


def plugin_skills(root):
    """{plugin:skill} of the installed plugins."""
    table, out = fast_switch.pick.read_json(root / "plugins" / "installed_plugins.json").get("plugins"), set()
    for ident, rows in (table.items() if isinstance(table, dict) else ()):
        for row in rows if isinstance(rows, list) else [rows]:
            if isinstance(row, dict) and row.get("installPath"):
                out |= {"%s:%s" % (ident.split("@")[0], p.parent.name) for p in Path(str(row["installPath"])).glob("skills/*/SKILL.md")}
    return out


def state(root):
    """What this tool turned off, and the steps that `undo` walks back."""
    data = fast_switch.pick.read_json(root / "workbench-state" / "toggles.json")
    clean = {"skills": [], "deny": [], "plugins": [], "last": None, "before": {}}
    if isinstance(data.get("before"), dict):
        clean["before"] = data["before"]
    for key in ("skills", "deny", "plugins"):
        if isinstance(data.get(key), list):
            clean[key] = [v for v in data[key] if isinstance(v, str)]
    last = data.get("last")
    if isinstance(last, dict) and last.get("do") in ("on", "off") and isinstance(last.get("items"), list):
        clean["last"] = last
    return clean


def denied(settings):
    rules = settings.get("permissions")
    rules = rules.get("deny") if isinstance(rules, dict) else None
    return [r for r in rules if isinstance(r, str)] if isinstance(rules, list) else []


def off_skills(settings):
    table = settings.get("skillOverrides")
    return [n for n, v in table.items() if v == "off"] if isinstance(table, dict) else []


def usage(root, days):
    """(names used, complete?): skills and connector servers called in the transcripts of the last days. Names only."""
    used, left, since = set(), MAX_LOG, time.time() - days * 86400
    files = []
    for path in (root / "projects").rglob("*.jsonl"):
        try:
            info = path.stat()
        except OSError:
            continue
        if info.st_mtime >= since:
            files.append((info.st_mtime, info.st_size, path))
    for _, size, path in sorted(files, key=lambda f: -f[0]):
        if size > left:
            return used, False
        left -= size
        try:
            with open(path, encoding="utf-8", errors="replace") as handle:
                for line in handle:
                    if '"tool_use"' in line or "<command-name>" in line:
                        used |= set(re.findall(r'"name":\s*"mcp__(.+?)__', line))
                        used |= set(re.findall(r'"skill":\s*"([^"]+)"', line))
                        used |= set(re.findall(r"<command-name>/?([^<]+)</command-name>", line))
        except OSError:
            return used, False
    return used, bool(files)


def who(name, mine, by_mode):
    return "toggle" if name in mine else "mode" if name in by_mode else "user"


def hidden_server(rule):
    found = re.fullmatch(r"mcp__(.+?)(?:__\*)?", rule)
    return found[1] if found and "*" not in found[1] and "__" not in found[1].strip("_") else None


def listing(args, root, settings):
    record, mode = state(root), fast_switch.load_switches(root)
    have = skill_folders(root, args.project)
    off = off_skills(settings)
    used, complete = usage(root, args.days)
    names = sorted(set(have) | set(words(args.builtin)))
    servers = {hidden_server(r): r for r in denied(settings) if hidden_server(r)}
    on = {"skills": [n for n in names if n not in off],
          "plugins": [p for p, active in plugins(root, settings).items() if active],
          "connectors": [s for s in words(args.servers) if s not in servers]}
    found = {"on": on, "off": {
        "skills": {n: who(n, record["skills"], mode.get("skills", [])) for n in off},
        "plugins": [p for p, active in plugins(root, settings).items() if not active],
        "connectors": {s: who(r, record["deny"], mode.get("deny", [])) for s, r in servers.items()},
        "plugin_skills": [r[6:-1] for r in denied(settings) if re.fullmatch(r"Skill\([^():]+:[^()*]+\)", r)]}}
    if complete:
        found["unused"] = {"days": args.days,
                           "skills": sorted((n for n in on["skills"] if n not in used and n not in mb.PROTECTED and n not in KEEP),
                                            key=lambda n: -len(have.get(n, "").encode())),
                           "connectors": [s for s in on["connectors"] if s not in used and not part_of_app(s)]}
    else:
        found["unused"] = None  # no or too many transcripts: say nothing instead of guessing
    return found


def part_of_app(server):
    flat = fast_switch.normal(server)
    return any(flat == n.strip("_") or flat.startswith(n) for n in fast_switch.table()["never"])


def find(name, args, root, settings):
    """(kind, exact name) of what the user means."""
    kind, _, rest = name.partition(":")
    kind, wanted = (kind, rest) if kind in KINDS and rest else (None, name)
    flat = fast_switch.normal(wanted) or wanted.casefold()
    hidden = [hidden_server(r) for r in denied(settings) if hidden_server(r)]
    pools = {"skill": set(skill_folders(root, args.project)) | set(words(args.builtin)) | set(off_skills(settings))
             | set(fast_switch.table()["skills"]) | plugin_skills(root),
             "plugin": set(plugins(root, settings)), "connector": set(words(args.servers)) | set(hidden)}
    hits = []
    for group, pool in pools.items():
        if kind in (None, group):
            exact = [n for n in pool if wanted in (n, n.split("@")[0])]
            loose = [n for n in pool if flat in (fast_switch.normal(n.split("@")[0]), fast_switch.normal(re.sub(r"^claude_ai_", "", n)))]
            hits += [(group, n) for n in sorted(exact or loose)]
    if len(hits) > 1:
        raise Refused("%s means more than one thing" % name, choices=["%s:%s" % h for h in hits])
    if not hits:
        close = sorted("%s:%s" % (g, n) for g, pool in pools.items() if kind in (None, g) for n in pool
                       if flat and flat in fast_switch.normal(n))[:8]
        raise Refused("nothing here is called %s" % name, choices=close)
    return hits[0]


def check(kind, name):
    bare = name.split("@")[0]
    if (kind == "skill" and name in KEEP) or (kind == "plugin" and bare == "workbench"):
        raise Refused("%s stays on: it is the way to turn things back on" % name)
    if kind == "connector" and part_of_app(name):
        raise Refused("%s is a part of the Claude app, not a connector" % name)
    if kind == "connector" and not re.fullmatch(r"[\w.-]{1,80}", name):
        raise Refused("unusable connector name: %s" % name)


def rule_of(kind, name):
    return "mcp__%s__*" % name if kind == "connector" else "Skill(%s)" % name if ":" in name else None


def change(do, items, root, settings, record, mode):
    """Edit settings, record and the mode's record in place. Returns (changed, already, refused, plugin ids)."""
    changed, already, refused, ids = [], [], [], []
    for kind, name in items:
        label = "%s:%s" % (kind, name)
        if kind == "plugin":
            (already if plugins(root, settings).get(name) is (do == "on") else ids).append(label if plugins(root, settings).get(name) is (do == "on") else name)
            continue
        rule = rule_of(kind, name)
        if rule:
            rules = denied(settings)
            same = [r for r in rules if r == rule or (kind == "connector" and hidden_server(r) == name)]
            owned = set(record["deny"]) | set(mode.get("deny", []))
            if do == "off":
                if not same:
                    box = settings.setdefault("permissions", {})
                    if not isinstance(box, dict) or not isinstance(box.setdefault("deny", []), list):
                        raise Refused("settings.json has an unusual permissions block; left alone")
                    box["deny"].append(rule)
                (already if same else changed).append(label)
                if not same or rule in mode.get("deny", []):
                    record["deny"] = sorted(set(record["deny"]) | {rule})
                if rule in mode.get("deny", []):  # the next mode switch must not bring it back
                    mode["deny"].remove(rule)
                continue
            if any(r not in owned for r in same):
                refused.append({"name": label, "reason": "you or an administrator wrote this rule; remove it in settings.json", "rule": same[0]})
                continue
            if same:
                settings["permissions"]["deny"] = [r for r in settings["permissions"]["deny"] if r not in same]
            (changed if same else already).append(label)
            for box in (record, mode):
                if isinstance(box.get("deny"), list):
                    box["deny"] = [r for r in box["deny"] if r not in same]
            continue
        table = settings.setdefault("skillOverrides", {})
        if not isinstance(table, dict):
            raise Refused("settings.json has an unusual skillOverrides block; left alone")
        is_off = table.get(name) == "off"
        if do == "on" and (root / "skills-off" / name).is_dir() and not (root / "skills" / name).is_dir():
            refused.append({"name": label, "reason": "a mode parked this skill in skills-off; switch to a work mode that uses it"})
            continue
        (already if is_off is (do == "off") else changed).append(label)
        if do == "off":
            if not is_off and name in table:
                record["before"][name] = table[name]
            table[name] = "off"
            if not is_off or name in mode.get("skills", []):
                record["skills"] = sorted(set(record["skills"]) | {name})
        elif is_off:
            if name in record["before"]:
                table[name] = record["before"].pop(name)
            else:
                del table[name]
        for box in ([mode] if do == "off" else [record, mode]):
            if isinstance(box.get("skills"), list):
                box["skills"] = [n for n in box["skills"] if n != name]
        if not table:
            del settings["skillOverrides"]
    return changed, already, refused, ids


def run(do, items, args, root):
    store = mb.Store(str(root), False)
    settings = mb.read_settings(store)
    before = json.dumps(settings, sort_keys=True)
    record, mode = state(root), fast_switch.load_switches(root)
    mode_before = json.dumps(mode, sort_keys=True)
    for item in items:
        check(*item) if do == "off" else None
    changed, already, refused, ids = change(do, items, root, settings, record, mode)
    if json.dumps(settings, sort_keys=True) != before:
        mb.write_settings(store, settings)
    if json.dumps(mode, sort_keys=True) != mode_before:
        fast_switch.pick.write_json(root / "workbench-state" / "switches.json", mode)
    failed = []
    for ident in ids:
        prefix = mb.claude_argv()
        code, text = mb.run_claude(prefix, ["plugin", "enable" if do == "on" else "disable", ident], 120) if prefix else (None, "claude was not found")
        if code == 0:
            changed.append("plugin:" + ident)
            record["plugins"] = sorted((set(record["plugins"]) | {ident}) if do == "off" else (set(record["plugins"]) - {ident}))
        else:
            failed.append({"name": "plugin:" + ident, "reason": text.strip()[-200:]})
    if changed:
        record["last"] = {"do": do, "items": changed, "ts": int(time.time())}
    fast_switch.pick.write_json(root / "workbench-state" / "toggles.json", record)
    ko, steps = args.lang == "ko", []
    shown = [c.partition(":")[2] for c in changed if c.startswith("connector:")]
    if shown and do == "off":
        steps.append(("%s: 이 컴퓨터의 클로드에게만 숨겼습니다. 계정 연결까지 끊으려면 여기서 해제하세요: %s" if ko else
                      "%s: hidden from Claude on this computer only. To disconnect the account: %s") % (", ".join(shown), CONNECTORS))
    if any(c.startswith("plugin:") for c in changed):
        steps.append("플러그인은 새 세션부터, 또는 /reload-plugins 를 직접 입력하면 바뀝니다" if ko else
                     "Plugins change in a new session, or when you type /reload-plugins")
    if any(c.startswith("skill:") and ":" in c[6:] for c in changed) and do == "off":
        steps.append("플러그인 속 스킬은 실행만 막힙니다. 이름과 설명까지 빼려면 플러그인을 꺼야 합니다" if ko else
                     "A skill inside a plugin is only blocked. To drop its description too, turn the plugin off")
    for name in (c[6:] for c in changed if c.startswith("skill:") and do == "off"):
        for part in ("settings.json", "settings.local.json"):
            table = fast_switch.pick.read_json(Path(args.project) / ".claude" / part).get("skillOverrides")
            if isinstance(table, dict) and table.get(name) not in (None, "off"):
                steps.append(("%s: 프로젝트 설정(.claude/%s)이 우선해서 이 프로젝트에서는 켜져 있습니다" if ko else
                              "%s: the project's .claude/%s wins, so it stays on in this project") % (name, part))
    return {"ok": not failed and not refused, "done": do, "changed": changed, "already": already, "refused": refused, "failed": failed, "user_steps": steps}


def undo(args, root):
    last = state(root)["last"]
    if not last:
        raise Refused("nothing to undo")
    items = [tuple(i.split(":", 1)) for i in last["items"] if isinstance(i, str) and i.split(":", 1)[0] in KINDS]
    return run("on" if last["do"] == "off" else "off", items, args, root)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("command", choices=("list", "off", "on", "undo"))
    ap.add_argument("names", nargs="*")
    ap.add_argument("--servers", default="")
    ap.add_argument("--builtin", default="")
    ap.add_argument("--project", default=os.getcwd())
    ap.add_argument("--days", type=int, default=30)
    ap.add_argument("--lang", help="ko, en or another language; default: the stored one")
    ap.add_argument("--claude-dir", default=os.environ.get("CLAUDE_CONFIG_DIR") or "~/.claude")
    args = ap.parse_intermixed_args(argv)
    root = Path(args.claude_dir).expanduser().resolve()
    tag, args.lang = fast_switch.pick.chosen_lang(args.lang)
    try:
        if args.command == "list":
            result = listing(args, root, mb.read_settings(mb.Store(str(root), True)))
        elif args.command == "undo":
            result = undo(args, root)
        else:
            if not args.names:
                raise Refused("name what to turn %s" % args.command)
            settings = mb.read_settings(mb.Store(str(root), True))
            items = list(dict.fromkeys(find(n, args, root, settings) for n in args.names))
            result = run(args.command, items, args, root)
        code = 0 if result.get("ok", True) else 1
        result = fast_switch.pick.spoken(result, tag)
    except Refused as error:
        result, code = dict(error.more, error=str(error)), 2
    except (mb.Bad, OSError, ValueError) as error:
        result, code = {"error": str(error)}, 2
    sys.stdout.buffer.write((json.dumps(result, ensure_ascii=False) + "\n").encode("utf-8", "backslashreplace"))
    return code


if __name__ == "__main__":
    sys.exit(main())
