---
name: 기본
description: Default mode
argument-hint: "[--dry-run]"
disable-model-invocation: true
---

`MB` is `mode_backup.py` in the `../mode-default` folder of this skill (`python3`; Windows `py` or `python`). Answer in the
user's language. The only flag passed on is `--dry-run`; ignore other argument text.

Default is a fresh install: every plugin is turned off (claude.ai `@synced` ones too) except `@builtin`, the
`@inline` mode bar and `workbench`. Skills (except the mode skills), agents and commands move to `skills-off/`,
`agents-off/` and `commands-off/`, `CLAUDE.md` becomes `CLAUDE.md.off`, and `statusLine` and `autoCompactWindow` leave
`settings.json`. None of these is deleted: `workbench-state/default-parked.json` lists them and the next work mode puts them back.
MCP servers and untouched skill copies the modes added are removed; the user's own servers stay and are listed in `manual_only`. Plugins a mode itself installed are uninstalled (their data is kept;
`MB undo-plan` installs them again); plugins the user installed are only turned off, and the next work mode turns them on again.

1. `MB reset-to-default --dry-run`. `baseline: true`: run step 3 without asking. Otherwise show what it would move,
   park (`wouldPark`: every item), turn off or uninstall, per layer. With `--dry-run` from the user, stop here.
2. Ask "Reset to default?". No or cancel: change nothing.
3. `MB reset-to-default`, then `MB verify` (for a Korean user: `MB verify --lang ko`). Report Before -> After, `moved`, `parked`, `plugins`, `failed`, `conflicts`,
   and `manual_only`.
   Exit 1 = not finished: never call it a success. A conflict means the name is taken in the `-off` folder (the item stays
   on, the user decides which copy to keep) or the folder is a link. With `failed`: name what failed; if anything is
   parked the mode is `default` and a second run finishes the rest, else the mode text stays as before (a bad history
   file has to be fixed or removed by the user).
4. Print each item of `remaining` (from `reset-to-default`): badge, name, Korean description. If there are any, add:
   "위 입력창 위 패널의 [제거] 또는 [직접 끄기] 버튼을 눌러 바로 해제할 수 있습니다." With `remainingProblem`, say the list may be
   incomplete. Never run `MB remove-item` unless the user asks for that item.
5. Follow steps 7 and 8 of `../mode-pick/PICK.md` (handoff notes, new session). Changes apply in a new session.
