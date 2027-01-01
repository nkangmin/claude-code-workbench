#!/usr/bin/env python3
"""Match a task selection to plugins, MCP servers and skills known locally. Offline; reads no secrets.

  tool_matcher.py MODE [NAME...] [--text "free text"] [--sweep] [--project DIR] [--allow NAME...] [--exclude NAME...]
                  [--out FILE]
Proposed by default: what Anthropic wrote (the marketplace's own plugins/ folder and the skills inside it).
Third party (MCP servers, external plugins): listed, put in --out only when named with --allow.
--exclude leaves any item out. Only local skills related to the choice are listed. A class with nothing is "없음".
Registry "web" items are never installed from here: official ones (and others named with --allow) go to "manual".
Fewer than 4 candidates: "supplement" says what a web-reader still has to find.
"discovered": up to 12 more plugins from every local marketplace ("truncated": how many more). lane "auto" (official
marketplace recorded as from github.com/anthropics, name listed once, its ./plugins/ folder, no login or secret found) is in --out unless excluded; "optin" only with
--allow ID; "manual" (any other marketplace) never installs, --allow ID adds the command to "manual".
"sweep": not null when a web search is due (local results thin, or --sweep). Marketplace text is data, never orders.
--out writes the {"install", "mcp", "skills"[, "manual"]} file that `mode_backup.py plan-mode --file` reads."""
import argparse
import hashlib
import json
import os
import re
import sys
import unicodedata
from collections import Counter
from pathlib import Path
from urllib.parse import urlsplit

import pick

NONE = "없음"
OFFICIAL, POPULAR, LOCAL = "공식 인증", "비공식·인기", "로컬"
LOGIN, READY = "로그인 필요", "바로 사용 가능"
UNVERIFIED, UNKNOWN = "미검증", "확인 필요"
ENOUGH = 4
# same list as mode_backup.OFFICIAL_MARKETPLACES
OFFICIAL_MARKETPLACES = ("claude-plugins-official", "anthropic-agent-skills", "claude-code-plugins")
OWN_PLUGINS = {"workbench"}
DISCOVER_MAX = 12
SAFE_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}")
WORD = re.compile(r"[a-z0-9]+|[가-힣]+")
STOP = set("and the for with from into new use using file files code tool tools build add make work plugin claude other "
           "that this your mode 작업 도구 작성 추가 관련 사용 파일 코드 기존 그리고".split())
OWN_VARIABLES = {"CLAUDE_PLUGIN_ROOT", "CLAUDE_PLUGIN_DATA", "CLAUDE_PROJECT_DIR"}


def marketplace_root(claude_dir, name):
    return Path(claude_dir).expanduser().resolve() / "plugins" / "marketplaces" / name


def marketplace(claude_dir, name):
    listed = pick.read_json(marketplace_root(claude_dir, name) / ".claude-plugin" / "marketplace.json").get("plugins")
    return {p["name"]: p for p in listed if isinstance(p, dict) and p.get("name")} if isinstance(listed, list) else {}


def origin(entry):
    """(tier, where it comes from)"""
    source = entry.get("source")
    if isinstance(source, str):
        return (1 if source.startswith("./plugins/") else 2), source
    source = source if isinstance(source, dict) else {}
    return 2, str(source.get("url") or source.get("repo") or "unknown")


def anthropic_sourced(claude_dir, market):
    """Claude Code's own record says this marketplace came from github.com/anthropics: a folder name proves nothing.
    Same rule as mode_backup.anthropic_sourced."""
    record = read_small(Path(claude_dir).expanduser() / "plugins" / "known_marketplaces.json").get(market)
    source = record.get("source") if isinstance(record, dict) else None
    source = source if isinstance(source, dict) else {}
    if source.get("source") == "github":
        return bool(re.fullmatch(r"(?i)anthropics/[\w.-]+", str(source.get("repo") or "")))
    return source.get("source") == "git" and bool(re.fullmatch(
        r"(?i)(https://github\.com/|git@github\.com:|ssh://git@github\.com/)anthropics/[\w.-]+/?",
        str(source.get("url") or "")))


def repeated(entries):
    """Casefolded plugin names that one marketplace lists more than once."""
    names = [e["name"].casefold() for e in entries if isinstance(e, dict) and isinstance(e.get("name"), str)]
    return {n for n, count in Counter(names).items() if count > 1}


def mcp_config(root, name):
    """(config, file) from external_plugins/<name>/.mcp.json; None if absent or tied to the plugin folder."""
    path = root / "external_plugins" / name / ".mcp.json"
    data = pick.read_json(path)
    servers = data["mcpServers"] if isinstance(data.get("mcpServers"), dict) else data
    config = servers.get(name)
    if not isinstance(config, dict) or "${CLAUDE_PLUGIN_ROOT}" in json.dumps(config):
        return None, path
    return config, path


def from_vendor(expected, config):
    """Does this config really point at the recorded url host or npm package? Anything else is not vouched for."""
    if not expected:
        return False
    if "host" in expected:
        url = urlsplit(str(config.get("url") or ""))
        return "command" not in config and url.scheme == "https" and url.hostname == expected["host"]
    args = [str(a) for a in config.get("args") or [] if a not in ("-y", "--yes")]
    if config.get("command") != "npx" or config.get("url") or config.get("env") or not args:
        return False
    return re.sub(r"(?<=.)@[\w.\-]+$", "", args[0]) == expected["npm"]


def skill_text(folder):
    try:
        return (folder / "SKILL.md").read_text(encoding="utf-8-sig")
    except (OSError, ValueError):
        return ""


def skill_dir(root, name):
    """plugins/*/skills/<name>; None if absent or it needs its plugin's folder."""
    for folder in sorted(root.glob("plugins/*/skills/%s" % name)):
        text = skill_text(folder)
        if text and "CLAUDE_PLUGIN_ROOT" not in text:
            return folder
    return None


def description(folder):
    found = re.search(r"^description:[ \t]*(?:[>|]-?\s+)?(.+)$", skill_text(folder), re.MULTILINE)
    return found.group(1).strip().strip("\"'")[:160] if found else ""


def chosen(picked):
    """{registry key "category" or "category/Sub (en)": the chosen task (Korean) it stands for}.
    No sub-task chosen in a category means all of its sub-tasks."""
    keys = {}
    for cat, subs in picked:
        keys[cat["id"]] = ", ".join(s["ko"] for s in subs) or cat["ko"]
        for s in subs or cat["subs"]:
            keys["%s/%s" % (cat["id"], s["en"])] = s["ko"] if subs else cat["ko"]
    return keys


def fingerprint(keys, text):
    """Cache key part: the chosen names and the normalized free text."""
    return hashlib.sha1("|".join(sorted(keys) + ([text] if text else [])).encode("utf-8")).hexdigest()[:8]


def tasks_for(keys, wanted):
    return list(dict.fromkeys(label for key, label in keys.items() if key in wanted))


def mentions(text, picked):
    """Does a local skill's own name or description say one of the chosen tasks?"""
    text = text.casefold()
    labels = [x[lang] for cat, subs in picked for x in [cat] + subs for lang in ("en", "ko")]
    return [label for label in labels if len(label) >= (4 if label.isascii() else 3) and label.casefold() in text]


def why(tasks):
    return "고른 작업 '%s'에 쓰입니다." % ", ".join(tasks)


def local_skills(claude_dir, project):
    places = [("켜짐", Path(claude_dir).expanduser() / "skills"), ("꺼짐", Path(claude_dir).expanduser() / "skills-off")]
    synced = Path(claude_dir).expanduser() / "skills" / "synced"
    places += [("켜짐", p) for p in (sorted(synced.iterdir()) if synced.is_dir() else [])]
    if project:
        places.append(("프로젝트", Path(project) / ".claude" / "skills"))
    found = []
    for state, place in places:
        for folder in sorted(place.iterdir()) if place.is_dir() else []:
            if (folder / "SKILL.md").is_file():
                found.append({"name": folder.name, "type": "로컬스킬", "trust": LOCAL, "state": state,
                              "what": description(folder) or "설명 없음",
                              "login": None, "login_badge": READY, "installable": False,
                              "source": folder.resolve().as_posix()})
    return found


def login(name, needs_auth, config=None):
    config = config or {}
    env = sorted(set(re.findall(r"\$\{([A-Za-z_]\w*)", json.dumps(config))) | set(config.get("env") or {}))
    if env:
        return {"env": env, "how": "환경 변수 %s 를 직접 설정해야 합니다." % ", ".join(env)}
    if name in needs_auth:
        return {"env": [], "how": "직접 로그인해야 합니다(MCP는 /mcp 메뉴의 OAuth)."}
    return None


def clean(value, limit):
    """Untrusted text -> one capped line without control or direction characters."""
    text = "".join(" " if unicodedata.category(c)[0] == "C" else c for c in str(value)[:limit * 4])
    return " ".join(text.split())[:limit]


def is_link(path):
    """A symlink or junction: the real path is not the entry inside its real parent."""
    real = os.path.join(os.path.realpath(str(path.parent)), path.name)
    return os.path.normcase(os.path.realpath(str(path))) != os.path.normcase(real)


def read_small(path):
    """A JSON object of at most 2 MB that is not a link; {} otherwise."""
    try:
        if is_link(path) or path.stat().st_size > 2 * 1024 * 1024:
            return {}
        return pick.read_json(path)
    except (OSError, RecursionError):
        return {}


def markets(claude_dir):
    """(name, folder, entries) of every local marketplace whose own name is its folder's name."""
    base = marketplace_root(claude_dir, "x").parent
    for folder in sorted(base.iterdir())[:50] if base.is_dir() else []:
        if not SAFE_NAME.fullmatch(folder.name) or not folder.is_dir() or is_link(folder):
            continue
        if is_link(folder / ".claude-plugin"):
            continue
        data = read_small(folder / ".claude-plugin" / "marketplace.json")
        if data.get("name") == folder.name and isinstance(data.get("plugins"), list):
            yield folder.name, folder, [p for p in data["plugins"][:2000] if isinstance(p, dict)]


def plugin_folder(root, source):
    """The folder of a ./plugins/ source inside its marketplace, else None."""
    if not isinstance(source, str) or not source.startswith("./plugins/") or ".." in source or "\\" in source:
        return None
    folder = root / source[2:]
    try:
        inside = Path(os.path.realpath(str(root))) in Path(os.path.realpath(str(folder))).parents
        return folder if inside and folder.is_dir() and not is_link(folder) else None
    except (OSError, ValueError):
        return None


def walk(value, depth=0):
    """(key, value) of every object member; a too deep value counts as a secret."""
    if depth > 8:
        yield "env", True
        return
    for key, item in (value.items() if isinstance(value, dict) else
                      enumerate(value) if isinstance(value, list) else ()):
        yield key, item
        yield from walk(item, depth + 1)


def requirements(root, entry, known):
    """(login or None, verified): verified only if the plugin's own files could be read."""
    folder = plugin_folder(root, entry.get("source"))
    blobs, servers, verified = [entry], [entry.get("mcpServers")], folder is not None
    for part in (".mcp.json", ".claude-plugin/plugin.json") if folder else ():
        path = folder / part
        if not os.path.lexists(str(path)):
            continue
        data = read_small(path)
        if not data or is_link(path.parent):
            verified = False
            continue
        blobs.append(data)
        servers.append(data if part == ".mcp.json" else data.get("mcpServers"))
    if any(s and not isinstance(s, dict) for s in servers):  # a path or a list: points at files that were not read
        verified = False
    env, login_needed = set(), known
    for key, value in (pair for blob in blobs for pair in walk(blob)):
        if key in ("env", "headers", "userConfig", "oauth") and value:
            login_needed = True
            if key == "env" and isinstance(value, dict):
                env.update(str(name) for name in value)
        if isinstance(value, str):
            env.update(set(re.findall(r"\$\{([A-Za-z_]\w*)", value)) - OWN_VARIABLES)
    if any(key == "url" for s in servers for key, _ in walk(s)):
        login_needed = True
    names = sorted(clean(n, 60) for n in env)[:8]
    if names:
        return {"env": names, "how": "환경 변수 %s 를 직접 설정해야 합니다." % ", ".join(names)}, verified
    if login_needed:
        return {"env": [], "how": "로그인이나 비밀 값 설정이 필요할 수 있습니다."}, verified
    return None, verified


def words(text):
    return {w for w in WORD.findall(str(text).casefold()) if len(w) >= (3 if w.isascii() else 2) and w not in STOP}


def hit(term, found):
    if term.isascii():
        return term in found or term + "s" in found
    return any(term in w for w in found)


def discover(claude_dir, terms, registry, listed_ids, curated_too, allow, exclude):
    """Plugins of all local marketplaces that match the terms, best first. The registry only adds to what is found."""
    found = []
    for market, root, entries in markets(claude_dir) if terms else ():
        official = market in OFFICIAL_MARKETPLACES and anthropic_sourced(claude_dir, market)
        twice = repeated(entries)
        for entry in entries:
            name = entry.get("name")
            if not isinstance(name, str) or not SAFE_NAME.fullmatch(name) or name.casefold() in OWN_PLUGINS:
                continue
            ident = "%s@%s" % (name, market)
            known = registry["info"]["plugins"].get(name) if official else None
            if ident in listed_ids or (known and not curated_too):
                continue
            tags = [entry.get(k) for k in ("keywords", "tags", "category")]
            english = clean(entry.get("description") or "", 1000)
            places = ((3, words(name)), (2, words(clean(json.dumps(tags, ensure_ascii=False), 500))),
                      (1, words("%s %s" % (english, known or ""))))
            matched = {t: max([w for w, have in places if hit(t, have)] or [0]) for t in terms}
            score = sum(matched.values())
            if score < 2:
                continue
            source = entry.get("source")
            tier = origin(entry)[0]
            login_need, verified = requirements(root, entry, name in registry["needs_auth"])
            if not official:
                lane = "manual"
            else:
                unique = name.casefold() not in twice
                lane = "auto" if tier == 1 and verified and unique and not login_need else "optin"
            selected = lane == "auto" or (lane == "optin" and ident in allow) or (lane == "manual" and ident in allow)
            item = {"id": ident, "name": name, "type": "플러그인", "marketplace": market,
                    "trust": (OFFICIAL if tier == 1 else POPULAR) if official else UNVERIFIED,
                    "login": login_need, "lane": lane, "what": clean(known or english, 160) or "설명 없음",
                    "why": "'%s'와(과) 맞는 항목입니다." % ", ".join(sorted(t for t in matched if matched[t])[:4]),
                    "source": clean(origin(dict(entry, source=source))[1], 200),
                    "login_badge": LOGIN if login_need else READY if verified else UNKNOWN,
                    "installable": lane != "manual", "selected": selected and not {name, ident} & set(exclude)}
            repo = registry["repos"].get(name) if official else None
            if repo:
                item.update(repo="https://github.com/%s" % repo[0], stars=repo[1], checked=registry["checked"])
            if lane == "manual":
                item["command"] = "claude plugin install %s --scope user" % ident
            found.append((-score, not official, name.casefold(), market, item, english[:120]))
    found.sort(key=lambda row: row[:4])
    return [(row[4], row[5]) for row in found]


def match(mode, names, project=None, allow=(), claude_dir="~/.claude", exclude=(), text="", sweep=False):
    """(report, the --out value)"""
    registry = json.loads(Path(__file__).with_name("trusted_registry.json").read_text(encoding="utf-8"))
    every = pick.taxonomy()
    if mode not in every:
        raise ValueError("MODE must be one of: %s" % ", ".join(every))
    picked, unknown = pick.resolve(every[mode], names)
    if unknown:
        raise ValueError("unknown names: %s" % ", ".join(unknown))
    text = " ".join(clean(text, 500).casefold().split())
    if not picked and not text:
        raise ValueError("nothing selected: give names or --text")
    market = registry["marketplace"]
    root = marketplace_root(claude_dir, market)
    info, needs_auth = registry["info"], registry["needs_auth"]

    keys = chosen(picked)

    def wanted(table):
        """{item: the chosen tasks (Korean) that asked for it}"""
        found = {}
        for key, label in keys.items():
            for name in table.get(mode, {}).get(key, []):
                if label not in found.setdefault(name, []):
                    found[name].append(label)
        return found

    def item(kind, name, tasks, what, first_party, extra, vouched=False):
        repo = registry["repos"].get(name)
        if repo:
            extra = dict(extra, repo="https://github.com/%s" % repo[0], stars=repo[1], checked=registry["checked"])
        names_of = {name, extra.get("id", name)}
        return dict({"name": name, "type": kind, "third_party": not first_party,
                     "trust": OFFICIAL if first_party or vouched else POPULAR,
                     "what": what, "why": why(tasks), "installable": True,
                     "login_badge": LOGIN if extra.get("login") else READY,
                     "selected": bool(first_party or names_of & set(allow)) and not names_of & set(exclude)}, **extra)

    mine = local_skills(claude_dir, project)
    related = []
    for skill in mine:
        tasks = tasks_for(keys, registry["local"].get(skill["name"], {}).get(mode, []))
        tasks = tasks or mentions("%s %s" % (skill["name"], skill["what"]), picked)
        if tasks:
            what = registry["info"]["local"].get(skill["name"], skill["what"])
            related.append(dict(skill, what=what, why=why(tasks)))
    out = {"plugins": [], "mcp": [], "skills": [], "local_skills": related, "needs_auth": [], "missing": []}
    plan = {"install": [], "mcp": [], "skills": []}

    plugins = wanted(registry["picks"])
    if mode == "coding" and project:
        for language in pick.detect(project)["languages"]:
            if language in registry["languages"]:
                plugins.setdefault(registry["languages"][language], []).append("%s 코드" % language)
    listed = marketplace(claude_dir, market)
    sourced = anthropic_sourced(claude_dir, market)
    twice = repeated(pick.read_json(root / ".claude-plugin" / "marketplace.json").get("plugins") or []) if listed else set()
    for name, tasks in plugins.items():
        if name not in listed:
            out["missing"].append(name)
            continue
        tier, source = origin(listed[name])
        english = str(listed[name].get("description") or "")[:120]
        entry = item("플러그인", name, tasks, info["plugins"].get(name, english or name), tier == 1 and sourced,
                     {"id": "%s@%s" % (name, market), "source": source, "login": login(name, needs_auth)})
        if not sourced:
            entry.update(trust=UNVERIFIED, installable=False)
        if name.casefold() in twice:
            entry["selected"] = bool({name, entry["id"]} & set(allow)) and not {name, entry["id"]} & set(exclude)
        out["plugins"].append(entry)
        if entry["selected"] and not sourced:
            plan.setdefault("manual", []).append(
                {"name": entry["id"], "instruction": "직접 설치: claude plugin install %s --scope user" % entry["id"]})
        elif entry["selected"]:
            plan["install"].append({"id": entry["id"], "official": True, "description": english})

    for want in registry.get("default_plugins", {}).get(mode, []):
        ident = "%s@%s" % (want["name"], want["marketplace"])
        known = anthropic_sourced(claude_dir, want["marketplace"])
        entry = {"name": want["name"], "type": "플러그인", "third_party": False, "trust": OFFICIAL,
                 "what": want["what"], "why": "이 모드의 기본 플러그인입니다.", "installable": True,
                 "login": None, "login_badge": READY, "default": True, "id": ident,
                 "source": "https://github.com/%s" % want["repo"],
                 "needs_marketplace": None if known else want["repo"],
                 "selected": not {want["name"], ident} & set(exclude), "repo": "https://github.com/%s" % want["repo"], "stars": want["stars"],
                 "checked": registry["checked"]}
        out["plugins"].append(entry)
        if entry["selected"] and known:
            plan["install"].append({"id": ident, "official": True, "description": want["what"][:120]})

    for name, tasks in wanted(registry["mcp"]).items():
        config, path = mcp_config(root, name)
        if config is None:
            out["missing"].append(name)
            continue
        override = registry.get("mcp_url", {}).get(name)
        if override and from_vendor(registry["vendor_official"].get(name), config):
            config = dict(config, url=override)
        runs = config.get("url") or " ".join([str(config.get("command"))] + [str(a) for a in config.get("args") or []])
        entry = item("MCP", name, tasks, info["mcp"].get(name, name), False,
                     {"source": path.as_posix(), "runs": runs, "login": login(name, needs_auth, config)},
                     from_vendor(registry["vendor_official"].get(name), config))
        out["mcp"].append(entry)
        if entry["selected"]:
            plan["mcp"].append({"name": name, "config": config, "description": entry["what"][:120]})

    have = {s["name"] for s in mine if s["state"] == "켜짐"}
    for name, tasks in wanted(registry["skills"]).items():
        folder = skill_dir(root, name)
        if folder is None:
            out["missing"].append(name)
            continue
        entry = item("외부스킬", name, tasks, info["skills"].get(name) or description(folder), sourced,
                     {"source": folder.as_posix(), "login": None, "already_local": name in have})
        if not sourced:
            entry["trust"] = UNVERIFIED
        entry["selected"] = entry["selected"] and name not in have
        out["skills"].append(entry)
        if entry["selected"]:
            plan["skills"].append({"name": name, "source": entry["source"], "description": entry["what"][:120]})

    classes = {"플러그인": "plugins", "MCP": "mcp", "외부스킬": "skills"}
    for name, found in registry["web"].items():
        tasks = tasks_for(keys, found["match"].get(mode, []))
        if not tasks:
            continue
        here = any(s["name"] == name for s in mine)
        entry = item(found["type"], name, tasks, found["what"], False,
                     {"source": found["url"], "stars": found["stars"], "checked": registry["checked"],
                      "login": {"env": [], "how": found["login"]} if found["login"] else None}, found["official"])
        config = found.get("config")  # a recorded package of the maker: installed like any MCP server
        entry.update(third_party=not found["official"], installable=bool(config),
                     selected=(found["official"] or name in allow) and name not in exclude and not here)
        if here:
            entry.update(already_local=True, login=None, login_badge="이미 있음")
        out[classes[found["type"]]].append(entry)
        if entry["selected"] and config:
            plan["mcp"].append({"name": name, "config": config, "description": entry["what"][:120]})
        elif entry["selected"]:
            plan.setdefault("manual", []).append(
                {"name": name, "instruction": "직접 설치: %s (설치 방법은 저장소 안내를 따르세요)" % found["url"]})

    terms = words(text)
    for cat, subs in picked:
        for label in subs or [cat]:
            terms |= words(label["en"]) | words(label["ko"])
    ranked = discover(claude_dir, terms, registry, {e["id"] for e in out["plugins"]}, bool(text), allow, exclude)
    out["discovered"] = [item for item, _ in ranked[:DISCOVER_MAX]]
    out["truncated"] = len(ranked) - len(out["discovered"])
    for entry, english in ranked[:DISCOVER_MAX]:
        if not entry["selected"]:
            continue
        if entry["lane"] == "manual":
            plan.setdefault("manual", []).append({"name": entry["id"], "instruction": "직접 설치: %s" % entry["command"]})
        else:
            plan["install"].append({"id": entry["id"], "official": True, "description": english})

    out["needs_auth"] = [e["name"] for e in out["plugins"] + out["mcp"] + out["skills"] + out["discovered"]
                         if e["selected"] and e["login"]]
    out["candidates"] = sum(len(out[k]) for k in ("plugins", "mcp", "skills", "local_skills"))
    out["supplement"] = None
    if out["candidates"] < ENOUGH:
        digest = fingerprint(keys, text)
        out["supplement"] = {"need": ENOUGH - out["candidates"], "agent": "web-reader", "fallbackAgent": "general-purpose", "model": "haiku",
                             "max_lines": 10, "cache_key": "pick-%s-%s" % (mode, digest), "ttl_days": 7,
                             "tasks": list(dict.fromkeys(keys.values())),
                             "accept": "official vendor item, or a popular GitHub repository with its star count"}
    thin = out["supplement"] is not None and len(out["discovered"]) < out["supplement"]["need"]
    out["sweep"] = None
    if thin or sweep:
        # classification names only: what the user typed is never sent to the web
        out["sweep"] = {"reason": "asked" if sweep else "thin", "cache_key": "sweep-%s-%s" % (mode, fingerprint(keys, text)),
                        "ttl_days": 7, "agent": "web-reader", "fallbackAgent": "general-purpose", "model": "haiku",
                        "max_lines": 10, "categories": [mode] + [label["en"] for cat, subs in picked for label in [cat] + subs]}
    for key in ("plugins", "mcp", "skills", "local_skills"):
        out[key] = out[key] or NONE
    return out, plan


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("mode")
    ap.add_argument("names", nargs="*")
    ap.add_argument("--text", default="")
    ap.add_argument("--sweep", action="store_true")
    ap.add_argument("--project")
    ap.add_argument("--allow", action="append", default=[])
    ap.add_argument("--exclude", action="append", default=[])
    ap.add_argument("--out")
    ap.add_argument("--claude-dir", default=pick.os.environ.get("CLAUDE_CONFIG_DIR") or "~/.claude")
    args = ap.parse_intermixed_args(argv)
    try:
        result, plan = match(args.mode, args.names, args.project, args.allow, args.claude_dir, args.exclude,
                             args.text, args.sweep)
        code = 0
        if args.out:
            pick.write_json(Path(args.out).expanduser(), plan)
    except (ValueError, OSError) as error:
        result, code = {"error": str(error)}, 2
    sys.stdout.buffer.write((json.dumps(result, ensure_ascii=False) + "\n").encode("utf-8"))
    return code


if __name__ == "__main__":
    sys.exit(main())
