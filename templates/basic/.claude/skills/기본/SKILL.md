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
`agents-off/` and `commands-off/`, the global `CLAUDE.md` is never touched, and `statusLine` and `autoCompactWindow` leave
`settings.json`. None of these is deleted: `workbench-state/default-parked.json` lists them and the next work mode puts them back
(it then parks local skills it does not call for in `skills-off/` again).
MCP servers and untouched skill copies the modes added are removed; the user's own servers stay and are listed in `manual_only`. Plugins a mode itself installed are uninstalled (their data is kept;
`MB undo-plan` installs them again); plugins the user installed are only turned off, and the next work mode turns them on again.

1. `MB reset-to-default --dry-run`. `baseline: true`: run step 3 without asking. Otherwise show what it would move,
   park (`wouldPark`: every item), turn off or uninstall, per layer. With `--dry-run` from the user, stop here.
2. Ask "Reset to default?", saying it also removes what is left on and can be removed. No or cancel: change nothing.
3. Connectors first, so the list is written once. In the desktop app call `mcp__ccd_connectors__session_connectors_status`
   (load it with ToolSearch if deferred; `claude mcp list` is wrong about connectors) and write every `connector` entry
   except `Claude Docs`, whatever its status (a signed-in connector that is switched off is still on the account), as
   `[{"id": ..., "name": ...}]` without a status, to a temp JSON file. Without that tool, write no file and never make up
   entries: the list then has no connectors, so say they were not checked.
4. `python3 ../mode-pick/fast_switch.py restore` shows the built-in skills and connectors again that a mode hid. Then
   `MB reset-to-default --connectors-file <TEMP_JSON>` (no `--connectors-file` without the file), then `MB verify`. In chat give only whether it succeeded, `failed`, `conflicts`
   and `manual_only` (no Before -> After table or counts).
   Exit 1 = not finished: never call it a success. A conflict means the name is taken in the `-off` folder (the item stays
   on, the user decides which copy to keep) or the folder is a link. With `failed`: name what failed; if anything is
   parked the mode is `default` and a second run finishes the rest, else the mode text stays as before (a bad history
   file has to be fixed or removed by the user).
   Then remove what you can: for each item of `default-remaining.json` (the `items` of this run; without it,
   `remaining` from `reset-to-default`) whose action type is `cli_remove` and that is not in `manual_only` (the user's own MCP servers stay), run `MB remove-item <kind> <id>`. With
   `remainingProblem` or `ok: false`, say the list may be incomplete.
   Show the result in one card with `mcp__visualize__show_widget` (call its `read_me` first), not as chat text. No
   checkboxes. Without that tool, list both parts in chat.
   - **Step 1: what was removed.** Every name in the `removed` lists of `verify`'s layers, in `parked`, in `plugins`
     (already-off ones too) and from `remove-item`, each once, with one short line in the user's language from the
     plugin's marketplace.json entry or the parked file's frontmatter in the `-off` folder (say what each
     setting are). One button, "Done" in the user's language, always enabled; it switches the card to step 2.
   - **Step 2: what you have to remove.** Only things that are not on this PC: the items still left that you cannot
     remove, and account plugins, skills and connectors: anything the user signed in to (Notion, Hugging Face, Google Drive)
     belongs here, also when the reset turned it off on this PC. Find account plugins with ListPlugins. Each row has name, description and a link to the page where it
     is removed: skills https://claude.ai/customize/skills/yours, plugins https://claude.ai/customize/plugins,
     connectors https://claude.ai/settings/connectors. Nothing of this kind: say so in the card.
   Local skills you can turn off yourself (`skills/synced/` too, with `"skillOverrides": {"<name>": "off"}` in
   `settings.json` after copying it to `backups/`) are not asked about: turn them off and list them in step 1. For
   synced ones the effect is not documented, so also keep them in step 2 and say a new session shows whether they are off.
5. Follow steps 7 and 8 of `../mode-pick/PICK_FULL.md` (handoff notes, new session). Changes apply in a new session.
