---
name: 기본
description: Default mode
argument-hint: "[--dry-run]"
disable-model-invocation: true
---

`MB` is `mode_backup.py` in the `../mode-default` folder of this skill (`python3`; Windows `py` or `python`). Answer in the
user's language. The only flag passed on is `--dry-run`; ignore other argument text.

Default is a fresh install: every plugin is turned off (claude.ai `@synced` ones too) except `@builtin`, the
`@inline` mode bar and `workbench`. Plugins a mode itself installed are uninstalled (their data is kept;
`MB undo-plan` installs them again); plugins the user installed are only turned off.

1. `MB reset-to-default --dry-run`. `baseline: true`: run step 3 without asking. Otherwise show what it would move,
   turn off or uninstall, per layer. With `--dry-run` from the user, stop here.
2. Ask "Reset to default?". No or cancel: change nothing.
3. `MB reset-to-default`, then `MB verify` (for a Korean user: `MB verify --lang ko`). Report Before -> After, `moved`, `plugins`, `failed`, `conflicts`,
   and `manual_only`.
   With `failed`: the mode text stays as before, but other moves may already be done; name what failed (a bad history
   file has to be fixed or removed by the user).
4. Follow steps 7 and 8 of `../mode-pick/PICK.md` (handoff notes, new session). Changes apply in a new session.
