# Pick a task, then switch mode (shared by /coding, /document, /data, /research and their Korean names)

Script: `pick.py` in this folder (`PICK`; run like `MB` in `../mode-undo/SWITCH.md`). Always add `--lang ko|en`.
Read `../mode-undo/SWITCH.md` too. Pass each `calls[i]` payload to AskUserQuestion unchanged, one call at a time.

1. `PICK stage1 MODE`. If there is a recent-combination call and the user takes it, go to step 4 with its labels.
   Otherwise ask the categories. A question left unanswered means none from that half.
2. `PICK stage2 MODE "Category" ...` with the chosen labels, then ask every call. Sub-tasks are optional.
3. Nothing chosen or cancelled: stop, change nothing (also with `--dry-run`).
4. `python3 tool_matcher.py MODE "Category" "Sub-task" ... --project PROJECT_FOLDER --out FILE` (FILE in a temp folder).
   Show each `ask` item with its source and let the user check which to install (none is preselected); run it again
   with `--allow NAME` for the checked ones only. Tell them `needs_auth` items need their own sign-in.
5. SWITCH.md's plan and apply steps for MODE (add `--file FILE` to `plan-mode`), with its "Apply this plan?"
   confirmation and `--dry-run`. Only this sets the mode.
6. Only after the apply succeeded: `PICK save MODE "Category" "Sub-task" ...` (or `PICK save MODE --recent`). Cancel,
   failure or `--dry-run`: never save. Free text from "Other" is not a label: leave it out and treat it as the task.
7. Start the task text, if any, with the selection in mind. No task text: say what was selected and wait.

Coding: never ask which programming language. Run `PICK detect PROJECT_FOLDER` and use what it lists.
