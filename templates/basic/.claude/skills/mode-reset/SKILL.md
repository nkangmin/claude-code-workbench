---
name: mode-reset
description: Turn off what mode switches turned on and clear the mode
argument-hint: "[--dry-run] [--include-orphans] [--clear-cache]"
disable-model-invocation: true
---

Script `mode_backup.py` in the `mode-default` skill folder (`MB`; run with `python3`, Windows `py` or `python`). Answer in
the user's language. Never uninstall, delete or overwrite.

Flags go straight to `MB reset-exec`: `--dry-run`, `--include-orphans` (also move back skills and agents with no
record), `--clear-cache` (only when asked).

1. `MB reset-exec --dry-run [flags]`. `baseline: true`: say "Already at the baseline" and stop. Show what it would
   move or turn off, plus `orphans` and `conflicts` (kept as they are).
2. Ask "Reset?". With `--dry-run` stop after step 1.
3. `MB reset-exec [flags]`: records a backup first (nothing changes if that fails), clears the mode, moves, turns
   off user-scope plugins, removes the MCP servers and skill copies the modes added, turns back on the plugins a mode
   turned off, and shows built-in skills and connectors again. Hand-made changes stay.
4. Report: `moved`, `plugins`, `mcp`, `externalSkills`, `restored`, `failed`, `conflicts`, `orphans`, `manual_only` (for the user to click).
   A cleared cache is not restored. Changes apply in a new session.
