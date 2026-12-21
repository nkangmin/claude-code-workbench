#!/usr/bin/env python3
"""Match a task selection to plugins, MCP servers and skills known locally. Offline; reads no secrets.

  tool_matcher.py MODE NAME... [--project DIR] [--allow NAME...] [--exclude NAME...] [--out FILE]
Proposed by default: what Anthropic wrote (the marketplace's own plugins/ folder and the skills inside it).
Third party (MCP servers, external plugins): listed, put in --out only when named with --allow.
--exclude leaves any item out. Local skills are listed only. A class with nothing is "없음".
--out writes the {"install", "mcp", "skills"} file that `mode_backup.py plan-mode --file` reads."""
import argparse
import json
import re
import sys
from pathlib import Path
from urllib.parse import urlsplit

import pick

NONE = "없음"
OFFICIAL, POPULAR, LOCAL = "공식 인증", "비공식·인기", "로컬"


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


def local_skills(claude_dir, project):
    places = [("켜짐", Path(claude_dir).expanduser() / "skills"), ("꺼짐", Path(claude_dir).expanduser() / "skills-off")]
    if project:
        places.append(("프로젝트", Path(project) / ".claude" / "skills"))
    found = []
    for state, place in places:
        for folder in sorted(place.iterdir()) if place.is_dir() else []:
            if (folder / "SKILL.md").is_file():
                found.append({"name": folder.name, "type": "로컬스킬", "trust": LOCAL, "state": state,
                              "what": description(folder) or "설명 없음",
                              "why": "이미 있는 스킬입니다. 설명이 선택한 작업과 맞는지 확인하세요.",
                              "login": None, "source": folder.resolve().as_posix()})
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

    def wanted(table):
        """{item: the chosen tasks (Korean) that asked for it}"""
        found = {}
        for cat, subs in picked:
            label = ", ".join(s["ko"] for s in subs) or cat["ko"]
            for name in table.get(mode, {}).get(cat["id"], []):
                found.setdefault(name, []).append(label)
        return found

    def item(kind, name, tasks, what, first_party, extra, vouched=False):
        keys = {name, extra.get("id", name)}
        return dict({"name": name, "type": kind, "third_party": not first_party,
                     "trust": OFFICIAL if first_party or vouched else POPULAR,
                     "what": what, "why": "'%s' 작업용: %s" % (", ".join(tasks), what),
                     "selected": bool(first_party or keys & set(allow)) and not keys & set(exclude)}, **extra)

    out = {"plugins": [], "mcp": [], "skills": [], "local_skills": local_skills(claude_dir, project),
           "needs_auth": [], "missing": []}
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

    have = {s["name"] for s in out["local_skills"] if s["state"] == "켜짐"}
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

    out["needs_auth"] = [e["name"] for e in out["plugins"] + out["mcp"] if e["selected"] and e["login"]]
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
