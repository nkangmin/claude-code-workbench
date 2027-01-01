---
name: document
description: Switch to writing documents by turning local skills, plugins and connectors on or off
argument-hint: "[task] [--dry-run] [--refresh]"
disable-model-invocation: true
---

Read `../mode-pick/PICK.md` from this skill's folder and follow it with MODE = `document`.
Arguments: $ARGUMENTS

Local preset (built into `MB plan-mode`; a hint for the plan input):
- On: documents, slides, PDF, writing, translation, drive and mail connectors already set up.
- Off: language servers, build, test, deploy and data-pipeline tools.
- Agents: `implementer` on; `debugger`, `architect` go to `agents-off/` in the same plan.

Helper: `python doc_lint.py PATH...` (this skill's folder; `--glossary`, `--max-chars`, `--style` for stock phrases).
Team: `scout` gathers terms and facts, `implementer` drafts long parts, `reviewer` checks claims against sources (opus for executive or legal text). Agent not installed: use `general-purpose` with an explicit model (haiku reads, sonnet writes, opus judges).
Steps per kind of work: `python3 ../../library/recipe.py list document` (Windows `py`; installed with install.py: `python3 ~/.claude/workbench-library/recipe.py list document`).
