---
name: start
description: First steps for a Claude Code beginner in this project (stack, safety check, three prompts to try, basic controls)
disable-model-invocation: true
---
If the request is `off` ($ARGUMENTS), run `python3 "${CLAUDE_SKILL_DIR}/scan.py" --coach off || python "${CLAUDE_SKILL_DIR}/scan.py" --coach off`, say coach mode is off, and stop.

Otherwise run this once and use its output instead of exploring. It never opens secret files or changes project files; it saves coach mode (in the Claude config folder) so later sessions keep it:
```bash
python3 "${CLAUDE_SKILL_DIR}/scan.py" --coach on || python "${CLAUDE_SKILL_DIR}/scan.py" --coach on
```
Beginners need no slash commands: just say what you want in plain Korean or English. Visual skill cards: `python3 <skills dir>/mode-default/mode_backup.py live-cards --html --open` (installed: `~/.claude/skills/mode-default/`; plugin: `${CLAUDE_PLUGIN_ROOT}/skills/mode-default/`). Saying "show my skills" also makes the router point Claude at it.
Then answer in the user's language (Korean if they write Korean, or if unsure ask), in everyday words, at most 25 lines:
1. **This project** what it is and how it is organized, 2-3 lines.
2. **Safety check** each scan warning in plain words with its `next` step (tracked secrets first), asking one yes per step. Change nothing without a yes, and do only the step approved. If the permission mode is `default`, you may offer `acceptEdits` (file edits run without asking, commands still ask, the command guard stays on) in `.claude/settings.local.json`; never suggest `bypassPermissions`. For `.env` protection, only after a yes, run `python3 "${CLAUDE_SKILL_DIR}/scan.py" --protect-env || python "${CLAUDE_SKILL_DIR}/scan.py" --protect-env` (adds `Read(**/.env)` to deny).
3. **Try one of these** three prompts built from real files in the scan: one question (explain), one small fix with a check, one plan-first task.
4. **Controls** `Esc` stop what is running · `/plan` plan before changing · `/rewind` go back to before a change · `/handoff` save notes · `/clear` start fresh (after /handoff).
If this is an ML project, add two lines within the limit: a Hugging Face connector or plugin, when connected, lets `/hf-models` search the Hub; keep `HF_TOKEN` in an environment variable, never in chat, code or a committed file.

From now on, after each change say what changed, how to check it and the next step, in plain words, and explain jargon. Coach mode stays on in new sessions until `/start off`.
