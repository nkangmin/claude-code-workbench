#!/usr/bin/env python3
"""The mode button in two commands: `offer` works everything out, one question goes to the user, `apply` does it.

  offer MODE [NAME...] [--text "..."] [--project DIR] [--servers A,B] [--lang CODE]
        what would be turned on and off, and at most 8 verified recommendations as ready AskUserQuestion questions.
        NAME is a category or sub-task of taxonomy.json. --servers: the X of every mcp__X__ tool in this session.
        Writes only workbench-state/offer.json.
  apply [--pick NAME...] [--keep NAME...] [--brain LABEL_OR_FOLDER]
        runs the backup, moves, plugin switches and installs of mode_backup.py for the saved offer, hides built-in
        skills (skillOverrides) and connector tools (permissions.deny) that do not fit, and prints the new mode's rules.
  restore   takes those settings entries back, exactly the ones it wrote (Default runs this)
Connectors are hidden from this computer's sessions, never disconnected from the account: no command can do that.
Offline except for what `claude plugin` itself fetches. Output: one JSON value; exit 2 = refused, nothing changed."""
import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import pick  # noqa: E402
import tool_matcher  # noqa: E402

LIMIT = 8  # recommendations, fewer than 10 and exactly two questions of four
MAX_AGE = 3600
WORD = {
    "ko": {"q": "%s 작업에 추가할 도구를 고르세요. 고르면 바로 적용합니다. (%d/%d)", "h": "추천 %d", "none": "추가 안 함",
           "none_d": "추천 없이 모드만 바꿉니다", "login": "로그인 필요", "ready": "바로 사용", "link": "링크로 직접 추가",
           "connector": "연결 자체를 끊으려면 앱 왼쪽 메뉴의 플러그인(또는 사용자 지정) > 커넥터에서 '%s' 를 해제하세요: https://claude.ai/customize/connectors",
           "add": "직접 추가: %s", "env": "환경 변수 %s 를 설정한 뒤 %s 을(를) 다시 선택하세요 (아직 추가하지 않았습니다)", "signin": "%s: 앱의 커넥터 화면 또는 새 세션의 /mcp 에서 로그인하세요"},
    "en": {"q": "Pick tools to add for %s. Picking applies them at once. (%d/%d)", "h": "Suggested %d", "none": "Add nothing",
           "none_d": "Only switch the mode", "login": "sign-in needed", "ready": "ready to use", "link": "add by link",
           "connector": "To disconnect '%s' itself: Plugins (or Customize) > Connectors in the app: https://claude.ai/customize/connectors",
           "add": "Add it yourself: %s", "env": "Set %s, then pick %s again (not added yet)", "signin": "%s: sign in on the app's connectors page, or with /mcp in a new session"},
}


class Refused(Exception):
    pass


def brain_module():
    """workbench_brain next to the other hooks, or None when they are not installed."""
    folder = HERE.parent.parent / "hooks"
    if not (folder / "workbench_brain.py").is_file():
        return None
    sys.path.insert(0, str(folder))
    import workbench_brain
    return workbench_brain


def brain_question(root, lang, saved):
    """One question on where the second brain lives, until the user chose a folder; "later" rests it for 14 days."""
    brain = brain_module()
    if not brain or not brain.due(time.time()):
        return []
    asked = brain.question(lang)
    saved["brain"] = {"paths": asked["paths"], "later": asked["later"]}
    return [asked["question"]]


def brain_start(choice, saved):
    """(folder, error) for the label or the typed path the user chose."""
    brain, offered = brain_module(), saved.get("brain") or {}
    if not brain or not choice:
        return None, None
    if choice == offered.get("later"):
        brain.remember(later=int(time.time()))
        return None, None
    try:
        return brain.init((offered.get("paths") or {}).get(choice, choice), saved["lang"])[0], None
    except (brain.Bad, OSError) as error:
        return None, str(error)


def table():
    return json.loads((HERE / "switches.json").read_text(encoding="utf-8"))


def backup_module():
    sys.path.insert(0, str(HERE.parent / "mode-default"))
    import mode_backup
    return mode_backup


def normal(name):
    return re.sub(r"[^a-z0-9]+", "_", name.casefold()).strip("_")


def connector_modes(name, known):
    """The modes a connector serves; None = not known (left alone) or a part of the app."""
    flat = normal(name)
    if any(flat.startswith(n) or "_" + n in flat or flat == n.strip("_") for n in known["never"]):
        return None
    for key, modes in known["connectors"].items():
        if re.search(r"(?:^|_)%s(?:_|$)" % key, flat):
            return modes
    return None


def split_servers(mode, servers, known):
    """(hide, keep, unknown) of the given mcp__X__ names."""
    hide, keep, unknown = [], [], []
    for name in dict.fromkeys(s.strip() for s in servers if s.strip()):
        if not re.fullmatch(r"[\w.-]{1,80}", name):
            continue
        modes = connector_modes(name, known)
        (unknown if modes is None else keep if mode in modes else hide).append(name)
    return hide, keep, unknown


def builtin_off(mode, known):
    return sorted(name for name, modes in known["skills"].items() if mode not in modes)


def installed_plugins(root):
    found = pick.read_json(root / "plugins" / "installed_plugins.json").get("plugins")
    return set(found) if isinstance(found, dict) else set()


def recommend(report, root, merged):
    """At most LIMIT verified items the user does not have yet, best first. Never padded."""
    have, rows = installed_plugins(root), []
    enabled = pick.read_json(root / "settings.json").get("enabledPlugins")
    enabled = enabled if isinstance(enabled, dict) else {}
    for group in ("plugins", "mcp", "skills", "discovered"):
        for entry in report[group] if isinstance(report[group], list) else []:
            ident = entry.get("id", entry["name"])
            if entry.get("trust") != tool_matcher.OFFICIAL or entry.get("already_local") or entry["name"] in merged:
                continue
            if ident in have and enabled.get(ident) is not False:
                continue
            reasons = entry.get("why") or ""
            rows.append((not entry.get("default"), not entry.get("installable", True), group == "discovered", -reasons.count(","),
                         bool(entry.get("login")), -(entry.get("stars") or 0), entry["name"], entry))
    rows.sort(key=lambda r: r[:7])
    out, seen = [], set()
    for row in rows:
        if row[6] not in seen:
            seen.add(row[6])
            out.append(row[7])
    return out[:LIMIT]


def questions(items, label, lang):
    words, calls = WORD[lang], []
    if not items:
        return None
    parts = pick.pages(items)
    for n, part in enumerate(parts, 1):
        options = []
        for e in part:
            state = words["link"] if not e.get("installable", True) else words["login"] if e.get("login") else words["ready"]
            options.append((e["name"], "[%s · %s · %s] %s" % (e["type"], e["trust"], state, str(e["what"])[:90])))
        if len(options) < 2:
            options.append((words["none"], words["none_d"]))
        calls.append(pick.question(words["q"] % (label, n, len(parts)), words["h"] % n, options))
    return {"questions": calls}


def run_mb(root, *args):
    script = HERE.parent / "mode-default" / "mode_backup.py"
    done = subprocess.run([sys.executable, str(script), *args, "--claude-dir", str(root)], capture_output=True, timeout=600)
    try:
        return json.loads(done.stdout.decode("utf-8")), done.returncode
    except ValueError:
        raise Refused("mode_backup.py gave no JSON: %s" % done.stderr.decode("utf-8", "replace")[-200:])


def names_of(plan, key, kind):
    return [e["id"] for e in plan[key] if e["kind"] == kind]


def offer(args, root):
    known, lang = table(), args.lang
    if args.target not in pick.taxonomy():
        raise Refused("MODE must be one of: %s (Default: /mode-default)" % ", ".join(pick.taxonomy()))
    project = args.project or os.getcwd()
    names = args.names
    if not names and not args.text:
        raise Refused("name a category or give --text")
    report, _ = tool_matcher.match(args.target, names, project, claude_dir=str(root), text=args.text)
    mb = backup_module()
    servers = mb.mcp_servers(mb.Store(str(root), True))[0] or {}  # one the user already has is nothing to add
    items = recommend(report, root, set(known["merged_plugins"]) | set(servers))
    plan, code = run_mb(root, "plan-mode", args.target, "--lang", lang, "--project-dir", project, "--dry-run")
    if code:
        raise Refused(plan.get("error", "plan-mode failed"))
    hide, keep, unknown = split_servers(args.target, args.servers.split(","), known)
    picked = pick.resolve(pick.taxonomy()[args.target], names)[0]
    label = ", ".join(pick.labels(picked, lang)) or args.target
    saved = {"mode": args.target, "names": names, "text": args.text, "project": os.path.abspath(project), "lang": lang, "ts": int(time.time()),
             "items": [{k: e.get(k) for k in ("name", "id", "type", "installable", "login", "source", "needs_marketplace", "default")} for e in items],
             "hide": hide}
    ask = questions(items, label, lang)
    where = brain_question(root, lang, saved)
    if where:
        ask = {"questions": (ask["questions"] if ask else []) + where}
    pick.write_json(root / "workbench-state" / "offer.json", saved)
    off = {"skills": names_of(plan, "auto_disable", "skill"), "plugins": names_of(plan, "auto_disable", "plugin"),
           "mcp": names_of(plan, "auto_disable", "mcp"), "external_skills": names_of(plan, "auto_disable", "externalSkill"),
           "agents": names_of(plan, "auto_disable", "agent"), "builtin_skills": builtin_off(args.target, known), "connectors": hide}
    on = {"skills": names_of(plan, "auto_enable", "skill"), "plugins": names_of(plan, "auto_enable", "plugin"),
          "back_from_default": len(plan["restore"])}
    result = {"mode": args.target, "task": label, "turn_off": {k: v for k, v in off.items() if v}, "turn_on": {k: v for k, v in on.items() if v},
            "connectors_kept": keep, "connectors_unknown": unknown, "recommended": len(items), "ask": ask,
            "web_search": report["sweep"]["categories"] if report["sweep"] and len(items) < 2 else None}
    return dict(result, translate_to="en") if lang == "en" else result


def load_switches(root):
    return pick.read_json(root / "workbench-state" / "switches.json")


def taken_back(settings, record):
    """settings without the entries an earlier switch wrote; what the user changed since then stays."""
    skills = settings.get("skillOverrides")
    if isinstance(skills, dict):
        for name in record.get("skills", []):
            if skills.get(name) == "off":
                del skills[name]
        if not skills and record.get("made_skills"):
            del settings["skillOverrides"]
    rules = settings.get("permissions")
    if isinstance(rules, dict) and isinstance(rules.get("deny"), list):
        rules["deny"] = [r for r in rules["deny"] if r not in record.get("deny", [])]
        if not rules["deny"] and record.get("made_deny"):
            del rules["deny"]
        if not rules and record.get("made_permissions"):
            del settings["permissions"]
    return settings


def settings_switch(root, skills=(), servers=(), dry=False):
    """Hide built-in skills and connector tools in settings.json; replaces what the last switch hid."""
    mb = backup_module()
    store = mb.Store(str(root), dry)
    record = load_switches(root)
    settings = taken_back(mb.read_settings(store), record)
    new, problems = {"skills": [], "deny": []}, []
    table_ = settings.get("skillOverrides")
    if table_ is None:
        table_, new["made_skills"] = {}, True
    if skills and not isinstance(table_, dict):
        problems.append("skillOverrides in settings.json is not a table; built-in skills were not hidden")
    if isinstance(table_, dict):
        for name in skills:
            if name not in table_:  # the user's own entry wins
                table_[name] = "off"
                new["skills"].append(name)
        if table_:
            settings["skillOverrides"] = table_
    rules = [r for r in ("mcp__%s__*" % s for s in servers)]
    box = settings.get("permissions", {})
    if rules and not (isinstance(box, dict) and isinstance(box.get("deny", []), list)):
        problems.append("permissions in settings.json is unusual; connectors were not hidden")
    if rules:
        if "permissions" not in settings:
            settings["permissions"], new["made_permissions"] = {}, True
        box = settings["permissions"]
        if isinstance(box, dict):
            if "deny" not in box:
                box["deny"], new["made_deny"] = [], True
            if isinstance(box["deny"], list):
                new["deny"] = [r for r in rules if r not in box["deny"]]
                box["deny"] += new["deny"]
    if not dry:
        mb.write_settings(store, settings)
        pick.write_json(root / "workbench-state" / "switches.json", new)
    return dict(new, problems=problems)


def rules_text(mode, lang):
    for folder in (HERE.parent.parent / "hooks",):
        if (folder / "workbench_session.py").is_file():
            sys.path.insert(0, str(folder))
            import workbench_session as session
            brain = brain_module()
            return "\n".join(filter(None, (session.mode_rules(mode, session.KO if lang == "ko" else session.EN), brain.context(mode) if brain else "")))
    return ""


def apply(args, root):
    saved = pick.read_json(root / "workbench-state" / "offer.json")
    if not saved.get("mode") or time.time() - saved.get("ts", 0) > MAX_AGE:
        raise Refused("no fresh offer; run `offer` first")
    mode, lang = saved["mode"], args.lang_given or saved["lang"]
    lang = lang if lang in WORD else saved["lang"]
    words = WORD[lang]
    items = {e["name"]: e for e in saved["items"]}
    picks = [p for p in args.pick if p in items]
    wrong = [p for p in args.pick if p not in items and p != words["none"]]
    if wrong:
        raise Refused("not in the offer: %s" % ", ".join(wrong))
    failed, manual = [], []
    mb = backup_module()
    held = []  # a server that needs a variable which is not set would be added broken
    for name in picks:
        missing = [v for v in (items[name].get("login") or {}).get("env", []) if not os.environ.get(v)]
        if missing and items[name].get("installable", True):
            held.append(name)
            manual.append(words["env"] % (", ".join(missing), name))
    picks = [p for p in picks if p not in held]
    for name in [] if args.dry_run else picks:  # the official marketplace of a picked item, when this computer does not have it yet
        market = items[name].get("needs_marketplace")
        if market and items[name].get("installable"):
            prefix = mb.claude_argv()
            code = mb.run_claude(prefix, ["plugin", "marketplace", "add", market], 120)[0] if prefix else 1
            if code:
                failed.append({"name": name, "reason": "marketplace %s was not added" % market})
    leave = [n for n in items if n not in picks]
    everything, _ = tool_matcher.match(mode, saved["names"], saved["project"], claude_dir=str(root), text=saved["text"])
    for group in ("plugins", "mcp", "skills", "discovered"):  # nothing the user did not tick is installed
        leave += [e["name"] for e in (everything[group] if isinstance(everything[group], list) else []) if e["name"] not in picks]
    chosen = [n for name in picks for n in (name, items[name].get("id")) if n]
    _, extra = tool_matcher.match(mode, saved["names"], saved["project"], allow=chosen, claude_dir=str(root),
                                  exclude=[n for n in leave if n not in chosen], text=saved["text"])
    extra.pop("manual", None)
    with tempfile.TemporaryDirectory() as temp:
        wanted, plan_file = Path(temp) / "extra.json", Path(temp) / "plan.json"
        wanted.write_text(json.dumps(extra, ensure_ascii=False), encoding="utf-8")
        plan, code = run_mb(root, "plan-mode", mode, "--lang", lang, "--project-dir", saved["project"], "--file", str(wanted), "--out", str(plan_file))
        if code:
            raise Refused(plan.get("error", "plan-mode failed"))
        plan.pop("planFile", None)
        kept = set(builtin_off(mode, table())) | set(saved["hide"])
        kept |= {n for e in plan["auto_disable"] for n in (e["id"], e["id"].split("@")[0])}
        plan["auto_disable"] = [e for e in plan["auto_disable"] if not {e["id"], e["id"].split("@")[0]} & set(args.keep)]
        if args.dry_run:
            return {"ok": True, "dry_run": True, "mode": mode, "would_add": picks,
                    "would_turn_off": [e["id"] for e in plan["auto_disable"]]}
        plan_file.write_text(json.dumps(plan, ensure_ascii=False), encoding="utf-8")
        done, code = run_mb(root, "apply-plan", "--plan", str(plan_file), "--lang", lang)
    if "error" in done:
        raise Refused(done["error"])
    failed += done.get("failed", [])
    broken = {str(f.get("name", "")) for f in failed}
    for name in picks:  # no next step for something that was not added
        entry = items[name]
        if name in broken or entry.get("id") in broken:
            continue
        if not entry.get("installable", True):
            manual.append(words["add"] % entry["source"])
        elif entry.get("login"):
            manual.append(words["signin"] % name)
    unmatched = [k for k in args.keep if k not in kept]
    hidden = {"skills": [], "deny": []}
    try:
        hidden = settings_switch(root, [s for s in builtin_off(mode, table()) if s not in args.keep],
                                 [s for s in saved["hide"] if s not in args.keep])
        failed += [{"name": "settings.json", "reason": why} for why in hidden["problems"]]
    except (mb.Bad, OSError) as error:
        failed.append({"name": "settings.json", "reason": str(error)})
    if saved["names"]:
        pick.run(argparse.Namespace(command="save", target=mode, names=saved["names"], recent=False, lang=lang, claude_dir=str(root)))
    brain_at, wrong = brain_start(args.brain, saved)
    if wrong:
        failed.append({"name": "brain", "reason": wrong})
    connectors = [s for s in saved["hide"] if "mcp__%s__*" % s in hidden["deny"]]
    if connectors:
        manual.append(words["connector"] % ", ".join(connectors))
    manual += [m.get("instruction", "") for m in done.get("manual_only", []) if isinstance(m, dict) and m.get("kind") != "mcp"][:5]
    plugins = [p["id"] for p in done.get("plugins", []) if isinstance(p, dict) and p.get("id")]
    (root / "workbench-state" / "offer.json").unlink(missing_ok=True)
    return {"ok": not failed, "keep_not_found": unmatched, "mode": mode, "task": pick.labels(pick.resolve(pick.taxonomy()[mode], saved["names"])[0], lang),
            "changes": (done.get("verify") or {}).get("text"), "builtin_skills_off": len(hidden["skills"]), "connectors_hidden": connectors,
            "failed": failed, "conflicts": done.get("conflicts", []), "user_steps": list(dict.fromkeys(m for m in manual if m)),
            "new_session_for": plugins + [m.get("name") for m in done.get("mcp", []) if isinstance(m, dict)],
            "brain": brain_at, "rules_now": rules_text(mode, lang)}


def restore(args, root):
    record = load_switches(root)
    settings_switch(root, dry=args.dry_run)
    if not args.dry_run:
        (root / "workbench-state" / "switches.json").unlink(missing_ok=True)
    return {"ok": True, "builtin_skills_on": record.get("skills", []), "connectors_shown": record.get("deny", [])}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("command", choices=("offer", "apply", "restore"))
    ap.add_argument("target", nargs="?")
    ap.add_argument("names", nargs="*")
    ap.add_argument("--text", default="")
    ap.add_argument("--project")
    ap.add_argument("--servers", default="")
    ap.add_argument("--pick", action="append", default=[])
    ap.add_argument("--keep", action="append", default=[])
    ap.add_argument("--brain", default="")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--lang", help="ko, en or another language; default: the stored one")
    ap.add_argument("--claude-dir", default=os.environ.get("CLAUDE_CONFIG_DIR") or "~/.claude")
    args = ap.parse_intermixed_args(argv)
    root = Path(args.claude_dir).expanduser().resolve()
    # The brain and the rules read the same folder. Never name the default one: with CLAUDE_CONFIG_DIR set, claude saves
    # MCP servers in <folder>/.claude.json, and the app reads ~/.claude.json.
    if root != Path("~/.claude").expanduser().resolve():
        os.environ["CLAUDE_CONFIG_DIR"] = str(root)
    args.lang_given = args.lang
    tag, args.lang = pick.chosen_lang(args.lang)
    try:
        result = {"offer": offer, "apply": apply, "restore": restore}[args.command](args, root)
        code = 0 if result.get("ok", True) else 1
        result = pick.spoken(result, tag)
    except (Refused, ValueError, OSError) as error:
        result, code = {"error": str(error)}, 2
    sys.stdout.buffer.write((json.dumps(result, ensure_ascii=False) + "\n").encode("utf-8", "backslashreplace"))
    return code


if __name__ == "__main__":
    sys.exit(main())
