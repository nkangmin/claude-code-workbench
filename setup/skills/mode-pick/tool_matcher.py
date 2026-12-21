#!/usr/bin/env python3
"""Match a task selection to plugins in the locally known official marketplace. Offline; reads no secrets.

  tool_matcher.py MODE NAME... [--project DIR] [--allow PLUGIN...] [--out FILE]
Tier 1: written by Anthropic (in the marketplace's own plugins/ folder), proposed for install.
Tier 2: third party listed there: shown with its source, installed only when named with --allow.
Anything the local marketplace does not list is reported as missing and never installed.
--out writes the {"install": [...]} file that `mode_backup.py plan-mode --file` reads."""
import argparse
import json
import sys
from pathlib import Path

import pick


def marketplace(claude_dir, name):
    path = Path(claude_dir).expanduser() / "plugins" / "marketplaces" / name / ".claude-plugin" / "marketplace.json"
    listed = pick.read_json(path).get("plugins")
    return {p["name"]: p for p in listed if isinstance(p, dict) and p.get("name")} if isinstance(listed, list) else {}


def origin(entry):
    """(tier, where it comes from)"""
    source = entry.get("source")
    if isinstance(source, str):
        return (1 if source.startswith("./plugins/") else 2), source
    source = source if isinstance(source, dict) else {}
    return 2, str(source.get("url") or source.get("repo") or "unknown")


def match(mode, names, project=None, allow=(), claude_dir="~/.claude"):
    registry = json.loads(Path(__file__).with_name("trusted_registry.json").read_text(encoding="utf-8"))
    every = pick.taxonomy()
    if mode not in every:
        raise ValueError("MODE must be one of: %s" % ", ".join(every))
    picked, unknown = pick.resolve(every[mode], names)
    if unknown:
        raise ValueError("unknown names: %s" % ", ".join(unknown))
    wanted = [p for cat, _ in picked for p in registry["picks"].get(mode, {}).get(cat["id"], [])]
    if mode == "coding" and project:
        wanted += [registry["languages"][l] for l in pick.detect(project)["languages"] if l in registry["languages"]]
    listed = marketplace(claude_dir, registry["marketplace"])
    out = {"install": [], "ask": [], "needs_auth": [], "missing": []}
    for name in dict.fromkeys(wanted):
        if name not in listed:
            out["missing"].append(name)
            continue
        tier, source = origin(listed[name])
        item = {"id": "%s@%s" % (name, registry["marketplace"]), "tier": tier, "source": source,
                "description": str(listed[name].get("description") or "")[:120], "official": True}
        if tier == 1 or name in allow or item["id"] in allow:
            out["install"].append(item)
            if name in registry["needs_auth"]:
                out["needs_auth"].append(name)
        else:
            out["ask"].append(item)
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("mode")
    ap.add_argument("names", nargs="+")
    ap.add_argument("--project")
    ap.add_argument("--allow", action="append", default=[])
    ap.add_argument("--out")
    ap.add_argument("--claude-dir", default=pick.os.environ.get("CLAUDE_CONFIG_DIR") or "~/.claude")
    args = ap.parse_intermixed_args(argv)
    try:
        result, code = match(args.mode, args.names, args.project, args.allow, args.claude_dir), 0
        if args.out:
            pick.write_json(Path(args.out).expanduser(), {"install": result["install"]})
    except (ValueError, OSError) as error:
        result, code = {"error": str(error)}, 2
    sys.stdout.buffer.write((json.dumps(result, ensure_ascii=False) + "\n").encode("utf-8"))
    return code


if __name__ == "__main__":
    sys.exit(main())
