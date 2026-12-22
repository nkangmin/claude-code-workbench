#!/usr/bin/env python3
"""Match a task selection to plugins, MCP servers and skills known locally. Offline; reads no secrets.

  tool_matcher.py MODE NAME... [--project DIR] [--allow NAME...] [--exclude NAME...] [--out FILE]
Proposed by default: what Anthropic wrote (the marketplace's own plugins/ folder and the skills inside it).
Third party (MCP servers, external plugins): listed, put in --out only when named with --allow.
--exclude leaves any item out. Only local skills related to the choice are listed. A class with nothing is "없음".
Registry "web" items are never installed from here: official ones (and others named with --allow) go to "manual".
Fewer than 4 candidates: "supplement" says what a web-reader still has to find.
--out writes the {"install", "mcp", "skills"[, "manual"]} file that `mode_backup.py plan-mode --file` reads."""
import argparse
import hashlib
import json
import re
import sys
from pathlib import Path
from urllib.parse import urlsplit

import pick

NONE = "없음"
OFFICIAL, POPULAR, LOCAL = "공식 인증", "비공식·인기", "로컬"
LOGIN, READY = "로그인 필요", "바로 사용 가능"
ENOUGH = 4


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


def match(mode, names, project=None, allow=(), claude_dir="~/.claude", exclude=()):
    """(report, the --out value)"""
    registry = json.loads(Path(__file__).with_name("trusted_registry.json").read_text(encoding="utf-8"))
    every = pick.taxonomy()
    if mode not in every:
        raise ValueError("MODE must be one of: %s" % ", ".join(every))
    picked, unknown = pick.resolve(every[mode], names)
    if unknown:
        raise ValueError("unknown names: %s" % ", ".join(unknown))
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
    for name, tasks in plugins.items():
        if name not in listed:
            out["missing"].append(name)
            continue
        tier, source = origin(listed[name])
        english = str(listed[name].get("description") or "")[:120]
        entry = item("플러그인", name, tasks, info["plugins"].get(name, english or name), tier == 1,
                     {"id": "%s@%s" % (name, market), "source": source, "login": login(name, needs_auth)})
        out["plugins"].append(entry)
        if entry["selected"]:
            plan["install"].append({"id": entry["id"], "official": True, "description": english})

    for name, tasks in wanted(registry["mcp"]).items():
        config, path = mcp_config(root, name)
        if config is None:
            out["missing"].append(name)
            continue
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
        entry = item("외부스킬", name, tasks, info["skills"].get(name) or description(folder), True,
                     {"source": folder.as_posix(), "login": None, "already_local": name in have})
        entry["selected"] = entry["selected"] and name not in have
        out["skills"].append(entry)
        if entry["selected"]:
            plan["skills"].append({"name": name, "source": entry["source"], "description": entry["what"][:120]})

    classes = {"플러그인": "plugins", "MCP": "mcp", "외부스킬": "skills"}
    for name, found in registry["web"].items():
        tasks = tasks_for(keys, found["match"].get(mode, []))
        if not tasks or any(s["name"] == name for s in mine):
            continue
        entry = item(found["type"], name, tasks, found["what"], False,
                     {"source": found["url"], "stars": found["stars"], "checked": registry["checked"],
                      "login": {"env": [], "how": found["login"]} if found["login"] else None}, found["official"])
        entry.update(third_party=not found["official"], installable=False,
                     selected=(found["official"] or name in allow) and name not in exclude)
        out[classes[found["type"]]].append(entry)
        if entry["selected"]:
            plan.setdefault("manual", []).append(
                {"name": name, "instruction": "직접 설치: %s (설치 방법은 저장소 안내를 따르세요)" % found["url"]})

    out["needs_auth"] = [e["name"] for e in out["plugins"] + out["mcp"] + out["skills"] if e["selected"] and e["login"]]
    out["candidates"] = sum(len(out[k]) for k in ("plugins", "mcp", "skills", "local_skills"))
    out["supplement"] = None
    if out["candidates"] < ENOUGH:
        digest = hashlib.sha1("|".join(sorted(keys)).encode("utf-8")).hexdigest()[:8]
        out["supplement"] = {"need": ENOUGH - out["candidates"], "agent": "web-reader", "fallbackAgent": "general-purpose", "model": "haiku",
                             "max_lines": 10, "cache_key": "pick-%s-%s" % (mode, digest), "ttl_days": 7,
                             "tasks": list(dict.fromkeys(keys.values())),
                             "accept": "official vendor item, or a popular GitHub repository with its star count"}
    for key in ("plugins", "mcp", "skills", "local_skills"):
        out[key] = out[key] or NONE
    return out, plan


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("mode")
    ap.add_argument("names", nargs="+")
    ap.add_argument("--project")
    ap.add_argument("--allow", action="append", default=[])
    ap.add_argument("--exclude", action="append", default=[])
    ap.add_argument("--out")
    ap.add_argument("--claude-dir", default=pick.os.environ.get("CLAUDE_CONFIG_DIR") or "~/.claude")
    args = ap.parse_intermixed_args(argv)
    try:
        result, plan = match(args.mode, args.names, args.project, args.allow, args.claude_dir, args.exclude)
        code = 0
        if args.out:
            pick.write_json(Path(args.out).expanduser(), plan)
    except (ValueError, OSError) as error:
        result, code = {"error": str(error)}, 2
    sys.stdout.buffer.write((json.dumps(result, ensure_ascii=False) + "\n").encode("utf-8"))
    return code


if __name__ == "__main__":
    sys.exit(main())
