---
name: data
description: Switch to data work by turning local skills, plugins and connectors on or off
argument-hint: "[task] [--dry-run] [--refresh]"
disable-model-invocation: true
---

Read `../mode-pick/PICK.md` from this skill's folder and follow it with MODE = `data`.
Arguments: $ARGUMENTS

Local preset (built into `MB plan-mode`; a hint for the plan input):
- On: spreadsheets, CSV, SQL, notebooks, charts, database connectors already set up.
- Off: deploy, design, slide and writing-only tools.
- Agents: `implementer`, `debugger` on; `architect` goes to `agents-off/` in the same plan.

Helper: `python data_profile.py FILE` (this skill's folder; CSV, TSV, JSON, JSONL, SQLite read-only; `--compare SOURCE OUTPUT --key KEY --sum COLS` checks a cleaned copy).
Team: `scout` inventories data, `implementer` writes the analysis script with sanity checks, `debugger` on failures, `reviewer` checks method (opus for money or production decisions). Agent not installed: use `general-purpose` with an explicit model (haiku reads, sonnet writes, opus judges).
Steps per kind of work: `python3 ../../library/recipe.py list data` (Windows `py`; installed with install.py: `python3 ~/.claude/workbench-library/recipe.py list data`).
