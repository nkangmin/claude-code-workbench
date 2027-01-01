#!/usr/bin/env python3
"""claude-code-workbench: install the user-wide Claude Code setup. Standard library only.

  (Windows: use "py" instead of "python3")

  python3 install.py                 show what would change (writes nothing)
  python3 install.py --apply         install the safe profile
  python3 install.py --apply --lean  also install the aggressive token savers
  python3 install.py --apply --stop-gate   also add the opt-in Stop hook (docs/en/13)
  python3 install.py --uninstall     remove what this installer added
  python3 install.py --check         report where the installed copy differs from this repo
  python3 install.py --apply --agents  also add the task-sized team (agents) and /orchestrate, /start, ... skills
  python3 install.py --apply --modes   also install /coding /document /research /data /design /mode-default /mode-reset
  --lang ko   Korean CLAUDE.md rules      --claude-dir DIR   default ~/.claude

Existing values are never overwritten: only missing keys and list items are added.
"""
import argparse
import hashlib
import json
import os
import re
import shutil
import stat
import sys
import time
from pathlib import Path

SOURCE = Path(__file__).resolve().parent / "setup"
BEGIN, END = "<!-- workbench:begin -->", "<!-- workbench:end -->"
MANIFEST = "workbench-manifest.json"
HOOKS = ["workbench_guard.py", "workbench_trim_tests.py",
         "workbench_nudge.py", "workbench_compact.py", "workbench_stop.py", "workbench_read_guard.py", "workbench_context.py",
         "workbench_scope.py", "workbench_session.py", "workbench_math.py", "workbench_fast_check.py",
         "workbench_state.py", "workbench_edit_guard.py", "workbench_orchestrate_guard.py", "workbench_router.py",
         "workbench_dispatch.py", "workbench_index.py", "workbench_modes.py",
         "workbench_ownership.py", "workbench_originals.py", "workbench_flow.py", "workbench_mcp_trim.py",
         "workbench_usage.py", "workbench_notes.py", "workbench_brain.py", "workbench_lang.py"]
# one process per event: the dispatcher runs these sub-hooks in order (they stay installed; it imports them)
DISPATCH = {"pre-bash": [HOOKS[0], HOOKS[19], HOOKS[1]], "pre-edit": [HOOKS[12], HOOKS[19], HOOKS[13], HOOKS[23]], "post-bash": [HOOKS[19]],
            "user-prompt": [HOOKS[6], HOOKS[7], HOOKS[19], HOOKS[14], HOOKS[24], HOOKS[22]], "stop": [HOOKS[24]], "session-start": [HOOKS[8], HOOKS[24], HOOKS[3]]}
D = HOOKS[15] + ":"
# (event, matcher on macOS/Linux, matcher on Windows, file); None = no matcher
EVENTS = [("PreToolUse", "Bash", "Bash|PowerShell", D + "pre-bash"),
          ("PostToolUseFailure", "Bash", "Bash", HOOKS[2]),
          ("PreToolUse", "Read|Grep|Glob", "Read|Grep|Glob", HOOKS[5]),
          ("UserPromptSubmit", None, None, D + "user-prompt"),
          # coach mode and, after a compaction, the pitfalls; its rules stay silent because CLAUDE.md already has them
          ("SessionStart", "startup|clear|compact", "startup|clear|compact", D + "session-start"),
          ("PostToolUse", "Edit|Write|MultiEdit", "Edit|Write|MultiEdit", HOOKS[10]),
          # reports an original data file that a command changed; silent outside data, document, research and design work
          ("PostToolUse", "Bash", "Bash|PowerShell", D + "post-bash"),
          # writes long connector results in a shorter form with every value kept
          ("PostToolUse", "mcp__.*", "mcp__.*", HOOKS[21]),
          # second brain: adds the finished turn to the day's log; prints nothing
          ("Stop", None, None, D + "stop"),
          # edit guard (silent unless a lock or scope is set) and beginner autopilot (denies an unplanned risky edit once)
          ("PreToolUse", "Edit|Write|MultiEdit|NotebookEdit", "Edit|Write|MultiEdit|NotebookEdit", D + "pre-edit")]
STOP = ("Stop", None, None, HOOKS[4])
# --agents: task-sized team and skills, copied from templates/basic/.claude (paths relative to ~/.claude)
TEAM_SOURCE = Path(__file__).resolve().parent / "templates" / "basic" / ".claude"
TEAM = (["agents/%s.md" % n for n in ("chief-orchestrator", "scout", "architect", "implementer", "debugger",
                                       "reviewer", "web-reader", "guide")]
        + ["skills/%s/SKILL.md" % n for n in ("orchestrate", "start", "safe-ask", "handoff", "kit-init", "hf-models", "fix", "check", "idea", "toggle")]
        + ["skills/start/scan.py", "skills/toggle/toggle.py"])
# --modes: work-mode switches
MODES = (["skills/%s/SKILL.md" % n for n in ("coding", "document", "research", "data", "design", "mode-reset",
                                          "기본", "mode-default", "코딩", "문서", "데이터", "리서치", "디자인", "mode-pick")]
         + ["skills/mode-pick/%s" % n for n in ("PICK.md", "PICK_FULL.md", "pick.py", "fast_switch.py", "switches.json", "taxonomy.json", "tool_matcher.py", "trusted_registry.json", "auth_check.py")]
         + ["skills/mode-default/mode_backup.py", "skills/mode-default/SWITCH.md", "skills/mode-default/catalog.json",
            "skills/mode-default/catalog_render.py", "skills/coding/code_map.py", "skills/coding/diff_audit.py",
            "skills/document/doc_lint.py", "skills/research/research_ledger.py", "skills/data/data_profile.py",
            "skills/design/design_lint.py"])
LIBRARY = "library/"  # --modes: playbooks and the word-for-word upstream texts, installed as ~/.claude/workbench-library/


def library_files():
    """Manifest keys of every file in setup/library."""
    return ["library/" + p.relative_to(SOURCE / "library").as_posix() for p in sorted((SOURCE / "library").rglob("*"))
            if p.is_file() and "__pycache__" not in p.parts]


RETIRED_TEAM = ["agents/searcher.md", "skills/team/SKILL.md"]  # replaced by scout and orchestrate
# /mode-undo was dropped (Default restores the baseline); its engine files now live in mode-default
RETIRED = RETIRED_TEAM + ["skills/mode-undo/%s" % n for n in ("SKILL.md", "mode_backup.py", "SWITCH.md", "catalog.json",
                                                              "catalog_render.py")]


PARKED = "workbench-state/default-parked.json"  # what /mode-default turned off; the next mode brings it back


def parked_items(root):
    """Names Default parked. A broken record stops the run (load_json) instead of recreating what is parked."""
    items = load_json(root / PARKED, {}).get("items")
    return items if isinstance(items, dict) else {}


def rules_path(root):
    """CLAUDE.md, or CLAUDE.md.off while Default has it parked."""
    md, off = root / "CLAUDE.md", root / "CLAUDE.md.off"
    return off if off.exists() and not os.path.lexists(md) and "CLAUDE.md" in parked_items(root) else md


def forget_parked(root):
    """After an uninstall: drop records of parked files that were ours and are gone, so nothing waits for them."""
    items = parked_items(root)
    left = {}
    for name, entry in items.items():
        folder, _, item = name.partition("/")
        places = [root / name, root / (folder + "-off") / item] if item else [root / name, root / (name + ".off")]
        if folder in ("settings", "plugins") or any(os.path.lexists(p) for p in places):
            left[name] = entry
    if left != items:
        write(root / PARKED, json.dumps({"version": 1, "items": left}, indent=2, ensure_ascii=False) + "\n")


def installed_path(root, key):
    """Manifest file keys: a bare hook name, or a path relative to ~/.claude. Other keys give None."""
    if key in TEAM or key in MODES or key in RETIRED:
        off = root / ("agents-off/" + key[7:])
        if key.startswith("agents/") and not (root / key).exists() and off.exists():
            return off  # a mode switch parked it; check, upgrade and uninstall follow it there
        parts = key.split("/")
        if parts[0] == "skills" and not os.path.lexists(root / "skills" / parts[1]) and (root / "skills-off" / parts[1]).is_dir():
            return root.joinpath("skills-off", *parts[1:])
        return root / key
    if key.startswith(LIBRARY) and ".." not in key.split("/"):
        return root / "workbench-library" / key[len(LIBRARY):]
    return root / "hooks" / key if key in HOOKS else None


def remove_empty(path, top):
    """Delete the now empty folders from path up to and including top."""
    while path == top or top in path.parents:
        if not path.is_dir() or any(path.iterdir()):
            return
        path.rmdir()
        path = path.parent


WINDOWS = os.name == "nt"


def handler_for(root, spec):
    """The settings handler for "workbench_x.py" or "workbench_dispatch.py:<event>" on this operating system."""
    name, _, extra = spec.partition(":")
    if not WINDOWS:
        default = Path("~/.claude").expanduser().resolve()
        folder = "$HOME/.claude" if root == default else str(root)
        return {"type": "command", "command": 'python3 "%s/hooks/%s"%s' % (folder, name, " " + extra if extra else "")}
    # Windows: hooks are spawned directly (exec form), so no shell or "python3" name is needed.
    return {"type": "command", "command": Path(sys.executable).as_posix(),
            "args": [(root / "hooks" / name).as_posix()] + ([extra] if extra else [])}


def commands(root, stop_gate=False):
    """[(event, matcher, hook handler)] for this operating system."""
    events = EVENTS + [STOP] * stop_gate
    return [(event, matcher if not WINDOWS else win, handler_for(root, name)) for event, matcher, win, name in events]


def legacy_handlers(root):
    """Handlers of the individual hooks the dispatcher replaced (older installs registered them one by one)."""
    return [handler_for(root, name) for names in DISPATCH.values() for name in names]


def profile(lean):
    """(scalar values, list items) to add."""
    values = {
        ("autoCompactWindow",): 200000,
        ("env", "MAX_MCP_OUTPUT_TOKENS"): "12000",
    }
    lists = {("permissions", "deny"): ["Read(**/.env)", "Read(~/.ssh/**)", "Read(~/.aws/**)"]}
    if lean:
        values.update({
            ("autoCompactWindow",): 150000,
            ("bashOutputMaxChars",): 15000,
            ("env", "CLAUDE_CODE_FILE_READ_MAX_OUTPUT_TOKENS"): "15000",
            ("env", "CLAUDE_CODE_SUBAGENT_MODEL"): "haiku",
            ("outputStyle",): "Concise",
            ("disableBundledSkills",): True,
            ("disableWorkflows",): True,
            ("enableArtifact",): False,
            ("syncClaudeAiSkills",): False,
            ("syncClaudeAiPlugins",): False,
            ("includeGitInstructions",): False,
            ("awaySummaryEnabled",): False,
            ("autoDreamEnabled",): False,
        })
    return values, lists


def parent(settings, path):
    node = settings
    for key in path[:-1]:
        node = node.setdefault(key, {})
        if not isinstance(node, dict):
            raise SystemExit("settings.json: '%s' is not an object; nothing was changed." % key)
    return node


def script_key(handler):
    """Which of our hooks a handler runs ("workbench_x.py", or "workbench_dispatch.py:<event>"), whatever its interpreter."""
    if not isinstance(handler, dict):
        return None
    args = handler.get("args")
    text = " ".join(map(str, [handler.get("command", "")] + (args if isinstance(args, list) else [])))
    match = re.search(r'(workbench_\w+\.py)"?(?:\s+([\w-]+))?', text)
    if not match or match.group(1) not in HOOKS:
        return None
    return match.group(1) + (":" + match.group(2) if match.group(1) == HOOKS[15] and match.group(2) else "")


def executable(handler):
    command = str(handler.get("command", ""))
    if "args" in handler:  # exec form: the command is the executable itself
        return command
    match = re.match(r'\s*(?:"([^"]*)"|(\S+))', command)
    return (match.group(1) or match.group(2) or "") if match else ""


def hook_problems(settings):
    """Our handlers that run twice or whose interpreter cannot be found."""
    problems, seen = [], {}
    for event, groups in (settings.get("hooks") or {}).items():
        for group in groups if isinstance(groups, list) else []:
            inner = group.get("hooks") if isinstance(group, dict) else None
            for h in inner if isinstance(inner, list) else []:
                key = script_key(h)
                if key:
                    seen.setdefault((event, key), []).append(h)
    for (event, key), found in seen.items():
        if len(found) > 1:
            problems.append("%s hook %s is registered %d times, so it runs more than once" % (event, key, len(found)))
        exe = executable(found[0])
        if "=" not in exe and not shutil.which(os.path.expanduser(exe)):
            problems.append("%s hook %s: interpreter %s was not found" % (event, key, exe))
    return problems


def has_hook(settings, handler):
    return any(h == handler
               for groups in settings.get("hooks", {}).values() if isinstance(groups, list)
               for group in groups if isinstance(group, dict)
               for h in group.get("hooks", []))


def merge(settings, lean, root, record, stop_gate=False):
    hooks, parked = commands(root, stop_gate), parked_items(root)
    values, lists = profile(lean)
    changes = []
    for path, value in values.items():
        node, key, name = parent(settings, path), path[-1], ".".join(path)
        if key not in node and "settings/" + name in parked:
            continue  # Default took it out; the next mode puts the recorded value back
        if key not in node:
            node[key] = value
            record["values"].append([list(path), value])
            changes.append("add %s = %s" % (name, json.dumps(value)))
        elif node[key] != value:
            changes.append("keep your %s = %s" % (name, json.dumps(node[key])))
    for path, items in lists.items():
        target = parent(settings, path).setdefault(path[-1], [])
        for item in items:
            if item not in target:
                target.append(item)
                record["items"].append([list(path), item])
                changes.append("add %s: %s" % (".".join(path), item))
    old = [h for h in legacy_handlers(root) if h in record["hooks"]]
    for event, groups in list(settings.get("hooks", {}).items()):
        if old and isinstance(groups, list):
            for group in groups:
                if isinstance(group, dict) and isinstance(group.get("hooks"), list):
                    gone = [h for h in group["hooks"] if h in old]
                    group["hooks"] = [h for h in group["hooks"] if h not in old]
                    for h in gone:
                        if h in record["hooks"]:
                            record["hooks"].remove(h)
                        changes.append("replace %s hook with the dispatcher: %s" % (
                            event, " ".join([h["command"], *h.get("args", [])])))
            settings["hooks"][event] = [g for g in groups if not isinstance(g, dict) or g.get("hooks")]
            if not settings["hooks"][event]:
                del settings["hooks"][event]
    for event, matcher, handler in hooks:
        key = script_key(handler)
        groups = [g for g in settings.get("hooks", {}).get(event, []) if isinstance(g, dict) and isinstance(g.get("hooks"), list)]
        found = [(g, h) for g in groups for h in g["hooks"] if script_key(h) == key]
        if found and (len(found) > 1 or found[0][1] != handler):  # another interpreter or a duplicate: fix in place
            first_group, first = found[0]
            first_group["hooks"] = [handler if h is first else h for h in first_group["hooks"]]
            extra = [h for _, h in found[1:]]
            for g in groups:
                g["hooks"] = [h for h in g["hooks"] if not any(h is e for e in extra)]
            for h in [first] + extra:
                if h in record["hooks"]:
                    record["hooks"].remove(h)
            record["hooks"].append(handler)
            settings["hooks"][event] = [g for g in settings["hooks"][event] if not isinstance(g, dict) or g.get("hooks")]
            changes.append("update %s hook %s: %s" % (event, key, " ".join([handler["command"], *handler.get("args", [])])))
        elif not found:
            group = {"matcher": matcher, "hooks": [handler]} if matcher else {"hooks": [handler]}
            settings.setdefault("hooks", {}).setdefault(event, []).append(group)
            record["hooks"].append(handler)
            changes.append("add %s hook (%s): %s" % (event, matcher or "all",
                                                    " ".join([handler["command"], *handler.get("args", [])])))
    return changes


def unmerge(settings, record):
    """Remove only what we added and the user has not changed since."""
    for path, value in record["values"]:
        node = parent(settings, path)
        if node.get(path[-1]) == value:
            del node[path[-1]]
    for path, item in record["items"]:
        target = parent(settings, path).get(path[-1], [])
        if item in target:
            target.remove(item)
    # manifests written by the first version stored the command string only
    ours = [{"type": "command", "command": h} if isinstance(h, str) else h for h in record["hooks"]]
    for event, groups in list(settings.get("hooks", {}).items()):
        if not isinstance(groups, list):
            continue
        for group in groups:
            if isinstance(group, dict) and "hooks" in group:
                group["hooks"] = [h for h in group["hooks"] if h not in ours]
        settings["hooks"][event] = [g for g in groups if not isinstance(g, dict) or g.get("hooks")]
        if not settings["hooks"][event]:
            del settings["hooks"][event]
    # drop containers that became empty
    for outer, inner in (("permissions", "deny"), (None, "permissions"), (None, "env"), (None, "hooks")):
        node = settings.get(outer, {}) if outer else settings
        if inner in node and not node[inner]:
            del node[inner]


def load_json(path, default):
    if not path.exists():
        return default
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except ValueError as error:
        raise SystemExit("%s is not valid JSON (%s); nothing was changed." % (path, error))
    if not isinstance(data, dict):
        raise SystemExit("%s is not a JSON object; nothing was changed." % path)
    return data


def write(path, text):
    path = Path(os.path.realpath(path))  # write through a symlink instead of replacing it
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name + ".tmp")
    if temp.exists():  # left over from an earlier failed run
        os.chmod(temp, stat.S_IWRITE | stat.S_IREAD)
        temp.unlink()
    try:
        temp.write_bytes(text.encode("utf-8"))  # keep line endings as given
        if path.exists() and path.stat().st_mode & stat.S_IWUSR:  # never copy a read-only mode onto the new file
            shutil.copymode(path, temp)
        os.replace(temp, path)
    except BaseException:
        if temp.exists():
            temp.unlink()
        raise


def need_writable(*paths):
    for path in paths:
        real = Path(os.path.realpath(path))
        if real.exists() and not os.access(real, os.W_OK):
            raise SystemExit("%s is read-only; nothing was changed. Make it writable and run again." % path)


def read_md(path):
    if not path.exists():
        return ""
    try:
        return path.read_bytes().decode("utf-8")
    except UnicodeDecodeError:
        raise SystemExit("%s is not UTF-8; nothing changed." % path)


def has_block(md):
    """Our rules block: BEGIN on its own line, then END on its own line. Prose quoting the markers does not count."""
    return re.search(r"^%s[ \t]*\r?$.*?^%s[ \t]*\r?$" % (re.escape(BEGIN), re.escape(END)), md, re.M | re.S) is not None


def remove(path, empty):
    """Delete a file we created; a symlink is the user's, so it stays with empty content."""
    if path.is_symlink():
        write(path, empty)
    elif path.exists():
        path.unlink()


def without_rules(md, record):
    """CLAUDE.md with our block (and the blank lines we put before it) taken out."""
    for newline in ("\n", "\r\n"):
        block = record["md"].replace("\n", newline)
        if block not in md:
            continue
        chunk = record.get("md_sep", "").replace("\n", newline) + block
        before, after = md.split(chunk if chunk in md else block, 1)
        if "md_sep" not in record:  # manifest from an older version
            rest = (before + after).strip()
            return rest + newline if rest else ""
        if before and after and not before.endswith("\n"):
            before += newline
        return before + after
    return md


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


# The kit's earlier name. Only this migration still knows it.
OLD = "playbook"
OLD_MANIFEST = OLD + "-manifest.json"
OLD_BEGIN, OLD_END = "<!-- %s:begin -->" % OLD, "<!-- %s:end -->" % OLD


def renamed(text):
    for old, new in ((OLD, "workbench"), (OLD.upper(), "WORKBENCH"), (OLD.title(), "Workbench")):
        text = text.replace(old, new)
    return text


def renamed_marks(text):
    """In the user's CLAUDE.md only markers and identifiers change (name_x, name:x, name-x), never their sentences."""
    return re.sub(r"(?i)%s(?=[_:-])" % OLD, lambda m: renamed(m.group(0)), text)


def migrate(root, settings, record, md):
    """Move an install made under the old name, in memory. Returns (md, file moves, changes).
    moves are (old path, new path or None to delete); nothing on disk is touched here."""
    moves, changes, notes = [], [], []
    hooks = {OLD + name[len("workbench"):] for name in HOOKS}
    files = {}
    for key, sha in record.get("files", {}).items():
        if not (key.startswith(OLD + "_") and key.endswith(".py")):
            files[key] = sha
            continue
        hooks.add(key)
        path = root / "hooks" / key
        if renamed(key) in HOOKS:  # the new copy is ours too, even if an earlier run stopped half way
            files.setdefault(renamed(key), digest(SOURCE / "hooks" / renamed(key)))
        if not path.is_file():
            continue
        if renamed(key) in HOOKS:  # replaced by the new copy; an edited one stays for the user
            if digest(path) == sha:
                moves.append((path, None))
                changes.append("remove hooks/%s (installed again as %s)" % (key, renamed(key)))
            else:
                notes.append("hooks/%s was edited, so it was left in place; nothing runs it now" % key)
        else:  # no longer shipped, but yours to keep: same content under the new name
            target = root / "hooks" / renamed(key)
            content = renamed(path.read_bytes().decode("utf-8")).encode("utf-8")
            if target.exists() and target.read_bytes() != content:  # someone else's file has the new name
                hooks.discard(key)
                files[key] = sha
                notes.append("hooks/%s exists, so hooks/%s was left as it is" % (renamed(key), key))
            else:
                moves.append((path, target))
                files[renamed(key)] = hashlib.sha256(content).hexdigest()
                changes.append("rename hooks/%s to %s" % (key, renamed(key)))
    record["files"] = files

    folders = ["$HOME/.claude", "~/.claude"] if root == Path("~/.claude").expanduser().resolve() else []
    folders += [str(root), root.as_posix()]
    ref = re.compile(r"((?:%s)[\\/]hooks[\\/])(%s)" % (
        "|".join(map(re.escape, folders)), "|".join(map(re.escape, sorted(hooks)))))

    def move(node):
        if isinstance(node, str):
            return ref.sub(lambda m: m.group(1) + renamed(m.group(2)), node)
        if isinstance(node, list):
            return [move(item) for item in node]
        if isinstance(node, dict):
            return {key: move(value) for key, value in node.items()}
        return node

    for name in ("hooks", "statusLine"):
        if name in settings and move(settings[name]) != settings[name]:
            settings[name] = move(settings[name])
            changes.append("point settings.json %s at the renamed hooks" % name)
    env = settings.get("env")
    if isinstance(env, dict):
        for key in [k for k in env if k.startswith(OLD.upper() + "_")]:
            if renamed(key) not in env:
                env[renamed(key)] = env.pop(key)
                changes.append("rename settings.json env %s to %s" % (key, renamed(key)))
    record["hooks"] = move(record.get("hooks", []))
    record["values"] = [[[renamed(part) for part in path], move(value)] for path, value in record.get("values", [])]

    block = re.search(r"^%s[ \t]*\r?$.*?^%s[ \t]*\r?$" % (re.escape(OLD_BEGIN), re.escape(OLD_END)), md, re.M | re.S)
    if block:
        md = md[:block.start()] + renamed_marks(block.group(0)) + md[block.end():]
        changes.append("rename the rules block in CLAUDE.md (your edits are kept)")
    if record.get("md"):
        record["md"] = renamed_marks(record["md"])

    for suffix in ("-state", "-evals"):
        old, new = root / (OLD + suffix), root / ("workbench" + suffix)
        if not old.is_dir():
            continue
        if not new.exists():
            moves.append((old, new))
            changes.append("rename %s/ to %s/" % (old.name, new.name))
            continue
        for child in sorted(old.iterdir()):
            if (new / child.name).exists():
                notes.append("%s/%s is in both folders; the old one was left" % (old.name, child.name))
            else:
                moves.append((child, new / child.name))
                changes.append("move %s/%s to %s/" % (old.name, child.name, new.name))
    if (root / OLD_MANIFEST).exists():
        changes.append("replace %s with %s" % (OLD_MANIFEST, MANIFEST))
    for key in sorted(k for k in os.environ if k.startswith(OLD.upper() + "_")):
        notes.append("your shell sets %s; rename it to %s or it no longer applies" % (key, renamed(key)))
    for note in notes:
        print("Note: " + note)
    return md, moves, changes


def apply_moves(root, moves, folder):
    """Do the file moves of a migration; hook files are copied into the backup folder first."""
    for old, new in moves:
        if old.parent == root / "hooks":
            (folder / "hooks").mkdir(exist_ok=True)
            shutil.copy2(old, folder / "hooks" / old.name)
            if new is not None:
                new.write_bytes(renamed(old.read_bytes().decode("utf-8")).encode("utf-8"))
            old.unlink()
        else:
            old.rename(new)
            if old.parent != root and not any(old.parent.iterdir()):
                old.parent.rmdir()


def backup(root):
    base = root / "backups" / ("workbench-" + time.strftime("%Y%m%d-%H%M%S"))
    folder, number = base, 1
    while folder.exists():
        number += 1
        folder = base.with_name("%s-%d" % (base.name, number))
    folder.mkdir(parents=True)
    for name in ("settings.json", "CLAUDE.md", "CLAUDE.md.off", MANIFEST, OLD_MANIFEST):
        if (root / name).exists():
            shutil.copy2(root / name, folder / name)
    # claude.ai sync folders can be removed by the lean profile
    for name in ("skills/synced", "plugins/synced"):
        if (root / name).is_dir():
            shutil.copytree(root / name, folder / name, symlinks=True)
    return folder


OUR_SCRIPT = re.compile(r"[\\/]hooks[\\/]((?:%s|workbench)_\w+\.py)" % OLD)


def leftover_script(root, handler):
    """The script name when a settings.json command runs a copy of our hook from <root>/hooks, else None."""
    if not isinstance(handler, dict):
        return None
    args = handler.get("args")
    text = " ".join(map(str, [handler.get("command", "")] + (args if isinstance(args, list) else [])))
    text = text.replace("\\", "/")
    bases = [root.as_posix()]
    if root == Path("~/.claude").expanduser().resolve():
        bases += ["$HOME/.claude", "~/.claude"]
    for match in OUR_SCRIPT.finditer(text):
        name = match.group(1)
        ours = renamed(name) in HOOKS or name == OLD + "_statusline.py"
        if ours and any(text[:match.start()].lower().endswith(b.lower()) for b in bases):
            return name
    return None


def plugin_guard(root, settings):
    """The installed folder of an enabled workbench plugin whose own hooks include the guard, else None."""
    enabled = settings.get("enabledPlugins")
    installed = load_json(root / "plugins" / "installed_plugins.json", {}).get("plugins", {})
    for key, on in (enabled.items() if isinstance(enabled, dict) else []):
        if on is not True or not key.startswith(("workbench@", "starter-kit@")):
            continue
        for entry in installed.get(key, []):
            hooks = Path(entry.get("installPath", "")) / "hooks"
            try:
                text = (hooks / "hooks.json").read_text(encoding="utf-8")
            except OSError:
                continue
            for name in (OLD, "workbench"):
                if "%s_dispatch.py" % name in text and "pre-bash" in text and (hooks / (name + "_guard.py")).is_file():
                    return hooks
    return None


def clean_legacy(root, apply):
    """Remove the copies of our hooks that run beside an enabled plugin. Values, deny rules, skills and
    agents stay. Hook files are moved into the backup folder, never deleted."""
    settings_path = root / "settings.json"
    settings = load_json(settings_path, {})
    if not plugin_guard(root, settings):
        print("No enabled workbench plugin with its own guard was found, so these hooks may be your only protection."
              " Nothing was changed. To move an old install to the new names: python3 install.py --apply")
        return 1
    removed, events = [], settings.get("hooks") if isinstance(settings.get("hooks"), dict) else {}
    for event, groups in list(events.items()):
        if not isinstance(groups, list):
            continue
        kept = []
        for group in groups:
            inner = group.get("hooks") if isinstance(group, dict) else None
            if not isinstance(inner, list):
                kept.append(group)
                continue
            left = [h for h in inner if not leftover_script(root, h)]
            removed += ["%s: %s" % (event, leftover_script(root, h)) for h in inner if leftover_script(root, h)]
            if left:
                kept.append(dict(group, hooks=left))
        if kept:
            events[event] = kept
        else:
            del events[event]
    if "hooks" in settings and not events:
        del settings["hooks"]
    if leftover_script(root, settings.get("statusLine")):
        removed.append("statusLine: %s" % leftover_script(root, settings.pop("statusLine")))
    names = [renamed(n) for n in HOOKS] + HOOKS + [OLD + n[len("workbench"):] for n in HOOKS] + [OLD + "_statusline.py"]
    files = sorted({root / "hooks" / n for n in names if (root / "hooks" / n).is_file()})
    print("Target: %s" % root)
    for item in removed:
        print("  - remove settings.json %s" % item)
    for path in files:
        print("  - move hooks/%s to the backup folder" % path.name)
    if not removed and not files:
        print("  - nothing to clean")
        return 0
    if not apply:
        print("Dry run: nothing was written. Add --apply to clean up.")
        return 0
    manifests = [p for p in (root / MANIFEST, root / OLD_MANIFEST) if p.exists()]
    need_writable(settings_path, *manifests)
    folder = backup(root)
    print("Backup: %s" % folder)
    (folder / "hooks").mkdir(exist_ok=True)
    write(settings_path, json.dumps(settings, indent=2, ensure_ascii=False) + "\n")
    for path in files:
        shutil.move(str(path), str(folder / "hooks" / path.name))
    gone = {p.name for p in files}
    for manifest in manifests:  # keep the rest of the record, so --uninstall still works
        record = load_json(manifest, {})
        record["files"] = {k: v for k, v in record.get("files", {}).items() if k not in gone}
        record["hooks"] = [h for h in record.get("hooks", []) if not leftover_script(
            root, {"command": h} if isinstance(h, str) else h)]
        record["values"] = [v for v in record.get("values", []) if v[0] != ["statusLine"]]
        write(manifest, json.dumps(record, indent=2, ensure_ascii=False) + "\n")
    print("Cleaned. The plugin's hooks still run. Restart Claude Code.")
    return 0


STATUSLINE, STATUS_RECORD = "workbench_statusline.py", "workbench-statusline.json"


def statusline(root, apply, replace=False, uninstall=False):
    """Set (or put back) only the statusLine setting and its script; hooks are not touched."""
    settings_path, record_path = root / "settings.json", root / STATUS_RECORD
    settings, record = load_json(settings_path, {}), load_json(record_path, {})
    source, target = SOURCE / "hooks" / STATUSLINE, root / "hooks" / STATUSLINE
    current = settings.get("statusLine")
    if uninstall:
        if not record:
            return 0
        if current == record["ours"]:
            if record.get("previous") is None:
                del settings["statusLine"]
            else:
                settings["statusLine"] = record["previous"]
        print("Status line: restore the setting from before%s" % ("" if apply else " (dry run)"))
    else:
        ours = {"type": "command", "command": '"%s" "%s"' % (Path(sys.executable).as_posix(), target.as_posix())}
        mine = bool(record) and current == record.get("ours")
        if current is not None and not mine and current != ours and not replace:
            print("You already have a status line, so nothing was changed:\n  %s\nTo replace it (it is saved and put"
                  " back on --uninstall) add --replace-statusline." % json.dumps(current, ensure_ascii=False))
            return 1
        if target.exists() and digest(target) not in (digest(source), record.get("sha")) and not replace:
            print("hooks/%s exists and differs; nothing was changed (--replace-statusline overwrites it)." % STATUSLINE)
            return 1
        previous = record.get("previous") if mine else current if current != ours else None
        record = {"ours": ours, "previous": previous, "sha": digest(source)}
        settings["statusLine"] = ours
        print("Status line: set statusLine to hooks/%s%s" % (STATUSLINE, "" if apply else " (dry run; add --apply)"))
    if not apply:
        return 0
    need_writable(settings_path)
    root.mkdir(parents=True, exist_ok=True)
    print("Backup: %s" % backup(root))
    if not uninstall:
        target.parent.mkdir(parents=True, exist_ok=True)
        if target.exists() and digest(target) != digest(source):
            shutil.copy2(target, target.with_name(target.name + ".before"))
        shutil.copyfile(source, target)
    write(settings_path, json.dumps(settings, indent=2, ensure_ascii=False) + "\n")
    if uninstall:
        if target.exists() and digest(target) == record["sha"]:
            target.unlink()
        record_path.unlink()
    else:
        write(record_path, json.dumps(record, indent=2, ensure_ascii=False) + "\n")
    return 0


def check(root, settings, record, md):
    """What differs between the installed copy and this repo. Writes nothing."""
    problems = []
    for name in HOOKS:
        target = root / "hooks" / name
        if not target.exists():
            problems.append("hooks/%s is missing" % name)
        elif digest(target) != digest(SOURCE / "hooks" / name):
            problems.append("hooks/%s differs from the repo" % name)
    for key in record["files"]:
        if key in TEAM or key in MODES:
            target = installed_path(root, key)
            if not target.exists():
                problems.append("%s is missing" % key)
            elif digest(target) != digest(TEAM_SOURCE / key):
                problems.append("%s differs from the repo" % key)
        elif key.startswith(LIBRARY):
            target, source = installed_path(root, key), SOURCE / key
            if not target.exists() or not source.exists() or digest(target) != digest(source):
                problems.append("%s is missing or differs from the repo" % key)
    problems += hook_problems(settings)
    for handler in record["hooks"]:
        if isinstance(handler, dict) and not has_hook(settings, handler):
            problems.append("hook no longer in settings.json: %s" % handler["command"])
    md = md.replace("\r\n", "\n")
    if not record["md"] or record["md"] not in md:
        problems.append("CLAUDE.md rules block is missing or was edited")
    elif not any(record["md"] == "%s\n%s%s\n" % (BEGIN, (SOURCE / ("CLAUDE.%s.md" % lang)).read_text(encoding="utf-8"), END)
                 for lang in ("en", "ko")):
        problems.append("CLAUDE.md rules are older than the repo (re-run: python3 install.py --apply)")
    window = settings.get("autoCompactWindow")
    per_model = settings.get("modelSettings") if isinstance(settings.get("modelSettings"), dict) else {}
    overridden = sorted(m for m, v in per_model.items()
                        if window and isinstance(v, dict) and v.get("autoCompactWindow") not in (None, window))
    if overridden:  # a per-model value wins over the top-level one, so compaction comes much later
        problems.append("modelSettings sets autoCompactWindow for %s, overriding %s; set those to %s or remove them"
                        % (", ".join(overridden), window, window))
    return problems


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--apply", action="store_true")
    mode.add_argument("--uninstall", action="store_true")
    mode.add_argument("--check", action="store_true")
    ap.add_argument("--clean-legacy", action="store_true",
                    help="with the plugin enabled, remove hook copies from settings.json (dry run without --apply)")
    ap.add_argument("--statusline", action="store_true",
                    help="only set the five-mode status line (dry run without --apply); works beside the plugin")
    ap.add_argument("--replace-statusline", action="store_true", help="with --statusline: replace your own status line")
    ap.add_argument("--lean", action="store_true")
    ap.add_argument("--stop-gate", action="store_true")
    ap.add_argument("--agents", action="store_true",
                    help="also install the orchestrator team (agents) and the /orchestrate, /start, /safe-ask, /handoff, /fix, /check, /idea, /toggle skills")
    ap.add_argument("--modes", action="store_true", help="also install the work-mode skills (/coding ... /mode-reset)")
    ap.add_argument("--lang", choices=["en", "ko"], default=None)
    ap.add_argument("--claude-dir", default=os.environ.get("CLAUDE_CONFIG_DIR") or "~/.claude")
    args = ap.parse_args(argv)

    root = Path(args.claude_dir).expanduser().resolve()
    if args.clean_legacy:
        if args.uninstall or args.check:
            ap.error("--clean-legacy works alone or with --apply")
        return clean_legacy(root, args.apply)
    if args.statusline:
        if args.check or args.uninstall:
            ap.error("--statusline works alone or with --apply")
        return statusline(root, args.apply, args.replace_statusline)
    if args.uninstall:
        statusline(root, True, uninstall=True)
    settings_path, md_path, manifest_path = root / "settings.json", rules_path(root), root / MANIFEST
    settings = load_json(settings_path, {})
    old_manifest = root / OLD_MANIFEST
    legacy = old_manifest.exists()
    installed = manifest_path.exists() or legacy
    empty = {"values": [], "items": [], "hooks": [], "files": {}, "md": None}
    record = load_json(manifest_path if manifest_path.exists() else old_manifest, empty)
    if legacy and manifest_path.exists():
        for key, sha in load_json(old_manifest, empty)["files"].items():
            if key.startswith(OLD + "_"):
                record["files"].setdefault(key, sha)
    md = original_md = read_md(md_path)

    if args.check:
        problems = check(root, settings, record, md) if manifest_path.exists() else ["not installed"]
        if legacy:
            problems = ["installed under the old name %r; run: python3 install.py --apply" % OLD]
        print("Target: %s" % root)
        for problem in problems or ["matches this repo"]:
            print("  - " + problem)
        return 1 if problems else 0

    md, moves, moved = migrate(root, settings, record, md)

    if args.uninstall:
        if not installed:
            print("Nothing installed by this script in %s." % root)
            return 0
        need_writable(settings_path, md_path)
        folder = backup(root)
        print("Backup: %s" % folder)
        unmerge(settings, record)
        if record.get("new_settings") and not settings:
            remove(settings_path, "{}\n")
        else:
            write(settings_path, json.dumps(settings, indent=2, ensure_ascii=False) + "\n")
        rest = without_rules(md, record) if record["md"] else md
        if rest != original_md:
            if rest or not record.get("new_md", True):
                write(md_path, rest)
            else:
                remove(md_path, "")
        for name, sha in record["files"].items():
            path = installed_path(root, name)
            if path and path.exists() and digest(path) == sha:
                path.unlink()
                if name.startswith(LIBRARY):
                    remove_empty(path.parent, root / "workbench-library")
                elif "/skills/" in "/" + name and not any(path.parent.iterdir()):
                    path.parent.rmdir()
        apply_moves(root, moves, folder)
        forget_parked(root)
        manifest_path.unlink(missing_ok=True)
        if legacy:
            old_manifest.unlink()
        if any((root / name).exists() and any((root / name).iterdir()) for name in ("skills-off", "agents-off", "mode-backup.history")) \
                or (root / "mode-backup.json").exists():
            print("Mode switches left records (mode-backup*) or turned-off items in skills-off/ or agents-off/. Move them back"
                  " to skills/ or agents/ by hand, or reinstall with --modes and run /mode-reset.")
        print("Removed what the installer added. Values you changed afterwards were left alone.")
        return 0

    adopted = []
    if not installed:
        record["new_settings"] = not settings_path.exists()
        # manifest lost: take over what is byte-for-byte ours; anything else stays untouched
        for name in HOOKS:
            target = root / "hooks" / name
            if target.is_file() and digest(target) == digest(SOURCE / "hooks" / name):
                record["files"][name] = digest(target)
                adopted.append(name)
        for event, _, handler in commands(root, args.stop_gate):
            if has_hook(settings, handler) and handler not in record["hooks"]:
                record["hooks"].append(handler)
                adopted.append(event)
        flat = md.replace("\r\n", "\n")
        for lang_ in ("en", "ko"):
            old = "%s\n%s%s\n" % (BEGIN, (SOURCE / ("CLAUDE.%s.md" % lang_)).read_text(encoding="utf-8"), END)
            if old in flat and flat.count(old) == 1:
                record["md"], record["md_sep"], record["new_md"] = old, "", False
                adopted.append("rules")
                break
    changes = moved + merge(settings, args.lean, root, record, args.stop_gate)
    if adopted:
        changes.append("re-adopt %d existing installed items (install manifest was missing)" % len(adopted))

    copies = []
    files = [(name, SOURCE / "hooks" / name) for name in HOOKS]
    team = args.agents or any(key in record["files"] for key in TEAM + RETIRED_TEAM)
    files += [(key, TEAM_SOURCE / key) for key in TEAM if team]
    modes = args.modes or any(key in record["files"] for key in MODES)
    files += [(key, TEAM_SOURCE / key) for key in MODES if modes]
    texts = [(key, SOURCE / key) for key in library_files()] if modes else []
    files += texts
    for name, source in files:
        target = installed_path(root, name)
        if target.exists() and digest(target) != digest(source) and digest(target) != record["files"].get(name):
            raise SystemExit("%s exists and was not installed by this script; nothing was changed." % target)
        if not target.exists() or digest(target) != digest(source):
            copies.append((source, target))
            if not name.startswith(LIBRARY):
                changes.append("copy %s" % (name if "/" in name else "hooks/" + name))
    fresh = sum(target.is_relative_to(root / "workbench-library") for _, target in copies)
    if fresh:
        changes.append("copy workbench-library (%d files)" % fresh)

    retired = [name for name in RETIRED if name in record["files"]]
    known = {key for key, _ in texts}
    retired += [name for name in record["files"] if texts and name.startswith(LIBRARY) and name not in known]
    changes += ["remove replaced %s" % name for name in retired]

    lang = args.lang
    if lang is None:  # keep the language of an installed block
        lang = "ko" if re.search("[가-힣]", record.get("md") or "") else "en"
    block = "%s\n%s%s\n" % (BEGIN, (SOURCE / ("CLAUDE.%s.md" % lang)).read_text(encoding="utf-8"), END)
    new_md = md
    if has_block(md) and record.get("md") and record["md"] != block:
        for newline in ("\n", "\r\n"):
            old = record["md"].replace("\n", newline)
            if md.count(old) == 1:  # exact recorded block: never hand-edited
                new_md = md.replace(old, block.replace("\n", newline))
                record["md"] = block
                changes.append("update rules in CLAUDE.md (%s)" % lang)
                break
        else:
            print("Note: your edited CLAUDE.md rules block was kept; the repo has newer rules (--check shows it).")
    elif has_block(md) and not record.get("md"):
        print("Note: CLAUDE.md rules block has no install record, so your copy was kept.")
    if not has_block(md):
        sep = "" if not md or md.endswith(("\n\n", "\n\r\n")) else "\n" if md.endswith("\n") else "\n\n"
        newline = "\r\n" if "\r\n" in md else "\n"
        new_md = md + (sep + block).replace("\n", newline)
        record["md_sep"], record["new_md"] = sep, not md_path.exists()
        record["md"] = block
        changes.append("append rules to CLAUDE.md (%s)" % lang)

    print("Target: %s" % root)
    for change in changes or ["nothing to change"]:
        print("  - " + change)
    if not args.apply:
        print("Dry run: nothing was written. Add --apply to install.")
        return 0
    if all(c.startswith("keep ") for c in changes):
        return 0

    need_writable(settings_path, manifest_path, *([md_path] if new_md != original_md else []))
    root.mkdir(parents=True, exist_ok=True)
    folder = backup(root)
    print("Backup: %s" % folder)
    for source, target in copies:
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, target)
    copied = {target for _, target in copies}
    for name, _ in files:
        target = installed_path(root, name)
        if target in copied or name in record["files"]:  # a matching file that was already there stays the user's
            record["files"][name] = digest(target)
    for name in retired:
        path = installed_path(root, name)
        if path.exists() and digest(path) == record["files"][name]:  # an edited copy stays the user's
            path.unlink()
            if name.startswith(LIBRARY):
                remove_empty(path.parent, root / "workbench-library")
            elif name.startswith("skills/") and not any(path.parent.iterdir()):
                path.parent.rmdir()
        del record["files"][name]
    write(settings_path, json.dumps(settings, indent=2, ensure_ascii=False) + "\n")
    if new_md != original_md:
        write(md_path, new_md)
    write(manifest_path, json.dumps(record, indent=2, ensure_ascii=False) + "\n")
    apply_moves(root, moves, folder)
    if legacy:
        old_manifest.unlink()
    print("Installed. Start a new session to use it.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
