#!/usr/bin/env python3
"""Stop hook (opt-in): if this turn edited code files and ran no test, build, lint
or script after the last edit (looking around does not count), ask Claude once to verify or say why it did not (idea from the
gstack and taskmaster Stop gates).

Off in default mode (no mode file). It blocks at most once per turn (stop_hook_active). Edits to .md/.txt and other
notes do not count, except in document, research and data mode, where their own files are what gets checked (workbench_modes.GATES). Turn off with WORKBENCH_DISABLED_HOOKS=stop.
"""
import json
import os
import re
import shlex
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from workbench_nudge import entries  # noqa: E402
from workbench_modes import DEFAULT, GATES  # noqa: E402
from workbench_session import active_mode  # noqa: E402

EDITS = {"Edit", "Write", "MultiEdit", "NotebookEdit"}
RUNS = {"Bash", "PowerShell"}
DOCS = (".md", ".txt", ".rst")
NOTES = DOCS + (".json", ".yaml", ".yml", ".toml", ".csv", ".lock")
REASON = ("Workbench: you edited code this turn and verified nothing after the last edit. "
          "Run a test or check and show the result, or say plainly what was not verified and why.")


CHECKERS = set("""pytest py.test tox nox jest vitest mocha ava playwright cypress karma phpunit pest rspec rake
mypy pyright ruff flake8 pylint bandit eslint tsc biome stylelint shellcheck hadolint yamllint markdownlint
golangci-lint staticcheck make cmake ninja ctest msbuild mvn mvnw gradle gradlew ant bazel xcodebuild swift
swiftc gcc g++ clang clang++ javac java rustc ruby perl php deno rscript julia lua invoke-pester
invoke-scriptanalyzer""".split())
SUBCOMMANDS = {"dotnet": {"test", "build", "run", "format", "publish", "msbuild"},
               "go": {"test", "run", "build", "vet"},
               "cargo": {"test", "build", "check", "clippy", "run", "bench", "nextest"},
               "npm": {"test", "t", "tst", "run", "run-script", "start"},
               "docker": {"build", "run", "exec", "compose"},
               "terraform": {"validate", "plan", "test"},
               "flutter": {"test", "analyze", "build", "run"},
               "dart": {"test", "analyze", "compile", "run"},
               "mix": {"test", "compile", "credo", "dialyzer"}}
NOT_SCRIPTS = {"install", "i", "add", "remove", "ls", "list", "why", "config", "info", "view", "init", "up",
               "upgrade", "outdated", "audit", "cache"}  # yarn, pnpm, bun run any other word as a script
WRAPPERS = {"sudo", "time", "nohup", "env", "command", "exec", "npx", "bunx", "timeout", "xvfb-run", "start-process", "uvx"}
SCRIPT = re.compile(r"\.(?:sh|ps1|py|js|mjs|cjs|ts|bat|cmd)$", re.I)
HEREDOC = re.compile(r"(<<-?[ \t]*(['\"]?)(\w+)\2[^\n]*)\n.*?(?:\n[ \t]*\3[ \t]*(?=\n|$)|$)", re.S)


def segments(command):
    """The simple commands in a shell line, each a list of words."""
    text = HEREDOC.sub(r"\1", command.replace("\r\n", "\n").replace("\\\n", " "))
    lex = shlex.shlex(text, posix=True, punctuation_chars="();<>|&\n")
    lex.whitespace, lex.whitespace_split, lex.commenters, lex.escape = " \t\r", True, "", ""
    try:
        words = list(lex)
    except ValueError:  # an unbalanced quote: split roughly
        words = re.sub(r"(&&|\|\||[;|\n])", r" \1 ", text).split(" ")
    part, comment = [], False
    for word in words + ["\n"]:
        if word and not set(word) - set("();<>|&\n") and ("\n" in word or not set(word) & set("<>")):
            if not comment or "\n" in word:  # ; inside a comment separates nothing
                yield part
                part, comment = [], False
        elif word.startswith("#"):
            comment = True
        elif word and not comment:
            part.append(word)


def checks(words, depth=0):
    """True if this simple command runs a test, build, linter, type checker or script."""
    while words:
        name = re.split(r"[\\/]", words[0])[-1].lower()
        if re.match(r"(?:\$env:)?[\w:]+=", words[0], re.I) or name in WRAPPERS:
            words = words[1:]
            while words and name in WRAPPERS and (words[0].startswith("-") or re.fullmatch(r"[\d.]+[smhd]?", words[0])):
                words = words[1:]
        elif name in ("poetry", "uv", "pipenv", "pdm", "bundle", "pnpm", "yarn") and words[1:2] in (["run"], ["exec"]) \
                and (name not in ("pnpm", "yarn") or words[1] == "exec"):
            words = words[2:]
        else:
            break
    if not words:
        return False
    path, args = words[0], words[1:]
    name = re.sub(r"\.(?:exe|cmd|bat)$", "", re.split(r"[\\/]", path)[-1].lower())
    if args and all(a in ("--version", "-V", "--help", "-h", "-version") for a in args):
        return False
    first = next((a for a in args if not a.startswith("-")), None)
    if re.fullmatch(r"python[\d.]*|py", name):
        if "-m" in args:
            return args[args.index("-m") + 1:][:1] not in (["pip"], ["venv"], [])
        return first is not None or "-c" in args or "-" in args
    if name == "node":
        return first is not None or bool({"-e", "-p", "--test", "--check"} & set(args))
    if name in ("bash", "sh", "zsh", "pwsh", "powershell", "cmd"):
        for i, arg in enumerate(args[:-1]):
            if arg.lower() in ("-c", "-lc", "-command", "/c"):
                return depth < 3 and any(checks(p, depth + 1) for p in segments(" ".join(args[i + 1:])))
        return any(SCRIPT.search(a) for a in args)
    if name in SUBCOMMANDS:
        return first in SUBCOMMANDS[name] or (name == "dotnet" and str(first).lower().endswith((".dll", ".cs")))
    if name in ("yarn", "pnpm", "bun"):
        return first is not None and first not in NOT_SCRIPTS
    if name in ("black", "prettier", "isort"):
        return "--check" in args or "--check-only" in args
    return name in CHECKERS or bool(SCRIPT.search(path)) or path.startswith(("./", ".\\"))


def verifies(command):
    return any(checks(part) for part in segments(str(command or "")))


def prompt(item):
    """True for a line the user typed (not a tool result or system text)."""
    if item.get("type") != "user" or item.get("isMeta"):
        return False
    content = (item.get("message") or {}).get("content")
    if isinstance(content, list):
        content = " ".join(b.get("text", "") for b in content if isinstance(b, dict) and b.get("type") == "text")
    return isinstance(content, str) and bool(content.strip()) and not content.lstrip().startswith("<")


def unverified(items, ignored=NOTES):
    """True if the last turn edited a file that counts and no verifying command ran after that edit."""
    start = max((i for i, item in enumerate(items) if prompt(item)), default=0)
    edited = False
    for item in items[start:]:
        content = (item.get("message") or {}).get("content") if item.get("type") == "assistant" else None
        for block in content if isinstance(content, list) else []:
            if not isinstance(block, dict) or block.get("type") != "tool_use":
                continue
            path = str((block.get("input") or {}).get("file_path") or (block.get("input") or {}).get("notebook_path") or "")
            if block.get("name") in EDITS and path and not path.lower().endswith(ignored):
                edited = True
            elif block.get("name") in RUNS and verifies((block.get("input") or {}).get("command")):
                edited = False
    return edited


def main():
    if {"stop", "all"} & set(os.environ.get("WORKBENCH_DISABLED_HOOKS", "").replace(",", " ").split()):
        return 0
    try:
        data = json.loads(sys.stdin.buffer.read())
        if data.get("stop_hook_active"):
            return 0
        mode = active_mode()
        if mode == DEFAULT:
            return 0
        counted, reason = GATES.get(mode, ((), REASON))
        ignored = tuple(n for n in NOTES if n not in counted)
        block = unverified(entries(data["transcript_path"]), ignored)
    except Exception:
        return 0
    if block:
        print(json.dumps({"decision": "block", "reason": reason}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
