---
name: coding
description: Switch to coding work by turning local skills, plugins and connectors on or off
argument-hint: "[task] [--dry-run] [--refresh]"
disable-model-invocation: true
---

Read `../mode-pick/PICK.md` from this skill's folder and follow it with MODE = `coding`.
Arguments: $ARGUMENTS

Local preset (built into `MB plan-mode`; a hint for the plan input):
- On: language servers, testing, review, debugging, git and build tooling.
- Off: office documents, slides, spreadsheets, research-only and data-analysis-only tools.
- With `--refresh`, take the languages from `pick.py detect` (never ask) and use them in the cache key (`coding:python`) and as a second line of the mode text.
- Agents: `implementer`, `debugger`, `architect` all on (they come back from `agents-off/` in the same plan).

Helper: `python code_map.py PATH|--changed` (this skill's folder) lists symbols with line ranges; `diff_audit.py` flags weakened tests, swallowed errors and debug lines in the diff.
Team: `scout` then `implementer` (L2); `architect`, `implementer`s, `debugger`, `reviewer` with approval (L3). Agent not installed: use `general-purpose` with an explicit model (haiku reads, sonnet writes, opus judges).
Steps per kind of work: `python3 ../../library/recipe.py list coding` (Windows `py`; installed with install.py: `python3 ~/.claude/workbench-library/recipe.py list coding`).
