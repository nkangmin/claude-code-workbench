---
name: research
description: Switch to research work by turning local skills, plugins and connectors on or off
argument-hint: "[task] [--dry-run] [--refresh]"
disable-model-invocation: true
---

Read `../mode-pick/PICK.md` from this skill's folder and follow it with MODE = `research`.
Arguments: $ARGUMENTS

Local preset (built into `MB plan-mode`; a hint for the plan input):
- On: web search and reading, paper and source search, notes, document export.
- Off: build, test, deploy, design and office-automation tools.
- Agents: `implementer`, `debugger`, `architect` go to `agents-off/` in the same plan (research uses `web-reader`, `scout`, `reviewer`).

Helper: `python research_ledger.py REPORT` (this skill's folder; `--max-age-days`).
Team: up to 4 `web-reader`s on separate questions, `scout` for the local cross-check, you synthesize, `reviewer` (opus for high-stakes decisions) looks for unsupported leaps and missing counter-evidence. Agent not installed: use `general-purpose` with an explicit model (haiku reads, sonnet writes, opus judges).
Steps per kind of work: `python3 ../../library/recipe.py list research` (Windows `py`; installed with install.py: `python3 ~/.claude/workbench-library/recipe.py list research`).
