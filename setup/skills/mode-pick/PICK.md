# Pick a task, then switch mode (shared by /coding, /document, /data, /research and their Korean names)

Script: `pick.py` in this folder (`PICK`; run like `MB` in `../mode-undo/SWITCH.md`). Always add `--lang ko|en`.
Read `../mode-undo/SWITCH.md` too. Pass each `calls[i]` payload to AskUserQuestion unchanged, one call at a time.

1. `PICK stage1 MODE`. If there is a recent-combination call and the user takes it, go to step 3 with `--recent`.
   Otherwise ask the categories. A question left unanswered means none from that half.
2. `PICK stage2 MODE "Category" ...` with the chosen labels, then ask every call. Sub-tasks are optional.
3. Nothing chosen or cancelled: stop, change nothing (also with `--dry-run`). With `--dry-run` do not save.
   Otherwise `PICK save MODE "Category" "Sub-task" ...` (or `PICK save MODE --recent`). Free text from "Other" is not a
   label: leave it out of `save` and treat it as part of the task.
4. SWITCH.md's plan and apply steps for MODE, with its "Apply this plan?" confirmation and `--dry-run`. Only this
   sets the mode.
5. Start the task text, if any, with the selection in mind. No task text: say what was selected and wait.

Coding: never ask which programming language. Run `PICK detect PROJECT_FOLDER` and use what it lists.
