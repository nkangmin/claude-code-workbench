#!/usr/bin/env python3
"""Read-only health report of a claude-code-workbench setup. Writes nothing.

  python tools/doctor.py [--claude-dir DIR] [--project DIR] [--json]

Exit 0: no FAIL, 1: any FAIL, 2: bad input. Secret values and file contents are never printed.
"""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

sys.dont_write_bytecode = True  # must come before importing install
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import install  # noqa: E402

MODES = ("default", "coding", "document", "research", "data", "design")
CACHE_TTL = 7 * 24 * 3600
ENV_RULE = re.compile(r"^Read\((?:\./|/{0,2}\*\*/)?\.env\*?\)$")
SECRET_NAME = re.compile(r"^(\.env(\.(?!(example|sample|template|dist)$).+)?|.+\.(pem|key|p12|pfx)"
                         r"|id_(rsa|dsa|ecdsa|ed25519)|credentials\.json|secrets\.json|\.netrc)$", re.I)


def show(path):
    """A path as text, with the home folder written as ~."""
    text, home = str(path), str(Path.home())
    norm = lambda s: os.path.normcase(s).replace("\\", "/")
    if norm(text) == norm(home) or norm(text).startswith(norm(home).rstrip("/") + "/"):
        text = "~" + text[len(home):]
    return text.replace("\\", "/")


class Report(list):
    def add(self, level, message, fix=""):
        self.append({"level": level, "message": message, "fix": fix})


def as_dict(value):
    return value if isinstance(value, dict) else {}


def read_json(report, path, level="FAIL"):
    """The object in path; {} when missing; None (and a report line) when unusable."""
    try:
        return install.load_json(path, {})
    except (SystemExit, OSError):
        report.add(level, "%s cannot be read as a JSON object" % show(path), "fix the JSON syntax in that file")
        return None


def handlers(settings):
    for groups in as_dict(settings.get("hooks")).values():
        for group in groups if isinstance(groups, list) else []:
            inner = as_dict(group).get("hooks")
            yield from (h for h in (inner if isinstance(inner, list) else []) if isinstance(h, dict))


def hook_names(handler):
    args = handler.get("args")
    text = " ".join(map(str, [handler.get("command", "")] + (args if isinstance(args, list) else [])))
    return [name for name in install.HOOKS if name in text or install.OLD + name[len("workbench"):] in text]


def dispatch_event(handler):
    """The event argument of a workbench_dispatch.py handler, else None."""
    args = handler.get("args")
    words = " ".join(map(str, [handler.get("command", "")] + (args if isinstance(args, list) else []))).split()
    for i, word in enumerate(words):
        if word.strip('"').endswith("workbench_dispatch.py") and i + 1 < len(words):
            return words[i + 1].strip('"')
    return None


def needed(names):
    """names and every hook module they import, so a missing library counts like a missing hook."""
    found, queue = set(), list(names)
    while queue:
        name = queue.pop()
        source = install.SOURCE / "hooks" / name
        if name in found:
            continue
        found.add(name)
        if source.is_file():
            text = source.read_text(encoding="utf-8")
            queue += [m + ".py" for m in re.findall(r"^\s*(?:from|import) (workbench_\w+)", text, re.M)]
            queue += [m + ".py" for m in re.findall(r'"(workbench_\w+)"', text)]  # the dispatcher imports by name
    return found


def check_hooks(report, root, settings, layers):
    record = read_json(report, root / install.MANIFEST) or {}
    ours = [h for h in handlers(settings) if hook_names(h)]
    plugins = {}
    for layer in layers:
        plugins.update(as_dict(layer.get("enabledPlugins")))
    plugin = any(k.startswith(("workbench@", "starter-kit@")) and v is True for k, v in plugins.items())
    old = [h for h in handlers(settings) if (install.leftover_script(root, h) or "").startswith(install.OLD)]
    if old and not plugin:
        report.add("FAIL", "%d settings.json hooks still run the old %s_* scripts" % (len(old), install.OLD),
                   "run python install.py --apply")
    if str(as_dict(settings.get("statusLine")).get("command", "")).find(install.OLD + "_statusline.py") >= 0:
        report.add("FAIL", "statusLine still runs %s_statusline.py" % install.OLD,
                   "run python install.py %s--apply" % ("--clean-legacy " if plugin else ""))
    if ours and plugin:
        report.add("FAIL", "install.py hooks and the workbench plugin are both enabled, so hooks fire twice",
                   "run python install.py --clean-legacy --apply")
    elif not (ours or plugin or record):
        report.add("WARN", "no workbench hooks are enabled", "run python install.py --apply or enable the plugin")
    else:
        report.add("PASS", "workbench hooks come from one source (%s)" % ("plugin" if plugin else "install.py"))
    covered = {n for h in ours for ev in [dispatch_event(h)] if ev for n in install.DISPATCH.get(ev, [])}
    for handler in ours:
        twice = [n for n in hook_names(handler) if n in covered]
        if twice:
            report.add("WARN", "%s is registered on its own and by workbench_dispatch.py, so it runs twice" % ", ".join(twice),
                       "run python install.py --apply to replace the old entries with the dispatcher")
    if any(layer.get("disableAllHooks") is True for layer in layers):
        report.add("FAIL", "disableAllHooks is true, so no safety hook runs", "remove disableAllHooks from settings")
    if not (ours or record):
        return
    before = len(report)
    for handler in ours:
        executable = install.executable(handler)
        if "=" not in executable and not shutil.which(os.path.expanduser(executable)):
            report.add("FAIL", "%s: executable %s was not found" % (", ".join(hook_names(handler)), show(executable)),
                       "run python install.py --uninstall, then --apply with a working Python")
    for problem in install.hook_problems(settings):
        if "registered" in problem:
            report.add("FAIL", problem, "run python install.py --apply (replaces the entries in place)")
    used = needed(name for h in ours for name in hook_names(h))
    for name in install.HOOKS:
        target, source = root / "hooks" / name, install.SOURCE / "hooks" / name
        if not target.is_file():
            report.add("FAIL" if name in used else "WARN", "hooks/%s is missing" % name, "run python install.py --apply")
        elif source.is_file() and install.digest(target) != install.digest(source):
            report.add("WARN", "hooks/%s differs from this repo" % name, "run python install.py --check")
    recorded = record.get("hooks")
    for handler in recorded if isinstance(recorded, list) else []:
        if isinstance(handler, str):
            handler = {"type": "command", "command": handler}
        if isinstance(handler, dict) and not any(h == handler for h in handlers(settings)):
            report.add("FAIL", "recorded hook %s is no longer in settings.json"
                       % (", ".join(hook_names(handler)) or "(unknown)"), "run python install.py --apply")
    if len(report) == before:
        report.add("PASS", "installed hooks, their executables and settings.json entries match")


def check_window(report, settings):
    window = settings.get("autoCompactWindow")
    models = sorted(m for m, v in as_dict(settings.get("modelSettings")).items()
                    if window and as_dict(v).get("autoCompactWindow") not in (None, window))
    if models:
        report.add("WARN", "modelSettings for %s overrides the top-level autoCompactWindow" % ", ".join(models),
                   "remove autoCompactWindow under modelSettings or make it equal the top-level value")
    else:
        report.add("PASS", "no per-model autoCompactWindow override")


COMPACT_ENV = ("CLAUDE_AUTOCOMPACT_PCT_OVERRIDE", "CLAUDE_CODE_AUTO_COMPACT_WINDOW", "DISABLE_AUTO_COMPACT",
               "DISABLE_COMPACT")


def check_compaction(report, settings, layers):
    """Only names are reported, never values."""
    names = sorted({n for layer in layers for n in COMPACT_ENV if n in as_dict(layer.get("env"))})
    if names:
        report.add("WARN", "settings env overrides compaction: %s" % ", ".join(names),
                   "remove those names from env in settings unless you set them on purpose")
    if any(layer.get("autoCompactEnabled") is False for layer in layers):
        report.add("WARN", "autoCompactEnabled is false, so conversations are not compacted automatically",
                   "remove autoCompactEnabled from settings")
    window = settings.get("autoCompactWindow")
    if window and any(layer.get("autoCompactWindow") not in (None, window) for layer in layers[1:]):
        report.add("WARN", "project settings override the user autoCompactWindow",
                   "remove autoCompactWindow from the project's .claude settings files")


def check_modes(report, root):
    before = len(report)
    try:
        mode = (root / "mode").read_text(encoding="utf-8-sig").split("\n")[0].strip().lower()
    except FileNotFoundError:
        mode = ""
    except (OSError, UnicodeError):
        mode = "?"
    if mode and mode not in MODES:
        report.add("WARN", "the mode file holds an unknown value", "run /mode-reset")
    records = [root / "mode-backup.json"]
    records += sorted((root / "mode-backup.history").glob("*.json"))
    recorded = set()
    for path in records:
        if not path.is_file():
            continue
        try:
            data = json.loads(path.read_text(encoding="utf-8-sig"))
            moves = [m["name"] for m in data["skillMoves"]]
            recorded.update(moves)
        except (OSError, ValueError, KeyError, TypeError):
            if not path.name.startswith("skipped-"):  # already set aside by mode_backup.py skip
                report.add("WARN", "mode backup %s is broken" % path.name, "run `mode_backup.py skip` (in skills/mode-default)")
    try:  # external skills the modes added and Default parked are recorded here
        recorded.update(json.loads((root / "workbench-state" / "managed.json").read_text(encoding="utf-8-sig"))["skills"])
    except (OSError, ValueError, KeyError, TypeError):
        pass
    parked, record = set(), root / "workbench-state" / "default-parked.json"
    if record.exists():  # what Default turned off; the next mode switch brings it back
        try:
            parked = set(json.loads(record.read_text(encoding="utf-8-sig"))["items"])
        except (OSError, ValueError, KeyError, TypeError):
            report.add("WARN", "workbench-state/default-parked.json is broken, so parked items will not come back",
                       "fix the JSON, or move the items back from the -off folders by hand")
    # an install made before the rename still records itself under the old name
    installed = any((root / n).is_file() for n in (install.MANIFEST, install.OLD_MANIFEST))
    for folder, kind in (("skills-off", "skills"), ("agents-off", "agents"), ("commands-off", "commands")):
        off = root / folder
        names = sorted(p.name for p in off.iterdir()
                       if (p.is_dir() if kind == "skills" else p.is_file() and p.suffix.lower() == ".md")
                       and not p.name.startswith(".")) if off.is_dir() else []
        orphans = [n for n in names if "%s/%s" % (kind, n) not in parked and (n not in recorded or not installed)]
        if orphans:
            report.add("WARN", "%s/ has %s with no install manifest or backup record: %s"
                       % (folder, kind, ", ".join(orphans)),
                       "move them back to commands/ by hand, or remove them" if kind == "commands" else
                       "run /mode-reset --include-orphans (python install.py --apply --modes adds it)")
    cache = root / "mode-research-cache.json"
    if cache.is_file():
        data = read_json(report, cache, "WARN")
        entries = as_dict((data or {}).get("entries"))
        stale = 0
        for entry in entries.values():
            saved = as_dict(entry).get("savedAt")
            stale += not isinstance(saved, (int, float)) or time.time() - saved > CACHE_TTL
        if stale:
            report.add("WARN", "%d research cache entries are older than 7 days" % stale,
                       "delete mode-research-cache.json; research will refill it")
    if len(report) == before:
        report.add("PASS", "mode, mode backups, the -off folders and research cache are consistent")


def git(folder, *args):
    env = dict(os.environ, GIT_OPTIONAL_LOCKS="0")
    return subprocess.run(["git", "-c", "core.fsmonitor=false", "-C", str(folder), *args],
                          capture_output=True, env=env, timeout=30)


def check_project(report, project, layers):
    try:
        top = git(project, "rev-parse", "--show-toplevel")
        if top.returncode:
            report.add("PASS", "%s is not a git repository; project checks skipped" % show(project))
            return
        repo = Path(top.stdout.decode("utf-8", "replace").strip())
        ignored = git(repo, "check-ignore", "-v", "--no-index", "--", ".env")
        tracked = git(repo, "ls-files", "-z")
    except (OSError, subprocess.SubprocessError):
        report.add("WARN", "git could not be run; project checks skipped", "install git or add it to PATH")
        return
    deny = []
    for layer in layers:
        rules = as_dict(layer.get("permissions")).get("deny")
        deny += rules if isinstance(rules, list) else []
    if any(isinstance(r, str) and ENV_RULE.match(r) for r in deny):
        report.add("PASS", "a deny rule keeps .env from being read")
    else:
        report.add("WARN", "no deny rule for reading .env", 'add "Read(**/.env)" to permissions.deny')
    # "source:line:pattern<TAB>path"; only a .gitignore inside the repo counts, not global excludes
    source = ignored.stdout.decode("utf-8", "replace").split("\t")[0].rsplit(":", 2)
    if ignored.returncode == 0 and source[0] == ".gitignore" and not source[-1].startswith("!"):
        report.add("PASS", ".gitignore covers .env")
    else:
        report.add("WARN", ".gitignore does not cover .env", "add a .env line to .gitignore")
    if tracked.returncode:
        report.add("WARN", "git ls-files failed; tracked files were not checked", "run git status in the project")
        return
    found = [p for p in tracked.stdout.decode("utf-8", "replace").split("\0") if SECRET_NAME.match(p.split("/")[-1])]
    if found:
        listed = ", ".join(p if p.isprintable() else repr(p) for p in found[:5])
        report.add("FAIL", "%d secret-looking file(s) tracked by git: %s" % (len(found), listed),
                   "git rm --cached them, add them to .gitignore and rotate any real secrets")
    else:
        report.add("PASS", "no secret-looking file names are tracked")


def diagnose(root, project):
    report = Report()
    settings = {}
    if not root.is_dir():
        report.add("FAIL", "claude dir %s does not exist" % show(root), "start Claude Code once or pass --claude-dir")
    else:
        settings = read_json(report, root / "settings.json")
    local = [read_json(report, project / ".claude" / name, "WARN") or {}
             for name in ("settings.json", "settings.local.json")]
    layers = [settings or {}] + local
    if root.is_dir():
        if settings is not None:  # unreadable settings would only produce false findings
            check_hooks(report, root, settings, layers)
            check_window(report, settings)
            check_compaction(report, settings, layers)
        check_modes(report, root)
    check_project(report, project, layers)
    return report


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--claude-dir", default=os.environ.get("CLAUDE_CONFIG_DIR") or "~/.claude")
    ap.add_argument("--project", default=".")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)
    try:
        root = Path(args.claude_dir).expanduser().resolve()
        project = Path(args.project).expanduser().resolve()
        if (root.exists() and not root.is_dir()) or not project.is_dir():
            ap.error("--claude-dir and --project must be folders")
        report = diagnose(root, project)
    except OSError as error:
        ap.error("cannot read: %s" % show(error.filename or error.strerror))
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        for item in report:
            print("%s  %s%s" % (item["level"], item["message"], " -> " + item["fix"] if item["fix"] else ""))
    return int(any(item["level"] == "FAIL" for item in report))


if __name__ == "__main__":
    sys.exit(main())
