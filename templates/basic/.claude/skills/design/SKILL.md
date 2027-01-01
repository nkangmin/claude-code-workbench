---
name: design
description: Switch to design work by turning local skills, plugins and connectors on or off
argument-hint: "[task] [--dry-run] [--refresh]"
disable-model-invocation: true
---

Read `../mode-pick/PICK.md` from this skill's folder and follow it with MODE = `design`.
`MB` there is `mode_backup.py` in `../mode-default` (rules: `../mode-default/SWITCH.md`).
Arguments: $ARGUMENTS

Local preset (built into `MB plan-mode`; a hint for the plan input):
- On: UI and graphic design, Figma, SVG, motion, design systems, browser screenshots.
- Off: data-pipeline, research-only and office-spreadsheet tools.
- Agents: `implementer` on; `debugger`, `architect` go to `agents-off/` in the same plan.

Helper: `python design_lint.py PATH...` (this skill's folder; `--json`, `--taste` for generic-looking patterns) checks SVG syntax and viewBox, CSS, token JSON
and basic accessibility. It is not a full validator: also look at the result in a browser.
Team: `scout` reads existing styles and tokens, `implementer` builds, `reviewer` checks accessibility and consistency. Agent not installed: use `general-purpose` with an explicit model (haiku reads, sonnet writes, opus judges).
Steps per kind of work: `python3 ../../library/recipe.py list design` (Windows `py`; installed with install.py: `python3 ~/.claude/workbench-library/recipe.py list design`).
