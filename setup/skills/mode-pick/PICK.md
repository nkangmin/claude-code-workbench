# The mode button (Default: `../mode-default/SKILL.md`)

`FAST` = `python3` (Windows `python`) `fast_switch.py` in this folder; `PICK` = `pick.py`. Both already know
the user's language: never ask about it; `--lang CODE` only when the user writes in another one. Output with `translate_to` (a language code) holds
English texts: put every question, label and description into that language yourself, keep tool names, and give the scripts the English label back. The user works in the desktop app: give clicks and links, never commands to type.
`--dry-run`: stop after step 2. `--refresh`, or FAST fails: follow `PICK_FULL.md` instead. Cancel changes nothing.

### 1. Task
Task text in the arguments: skip this step and pass it as `--text "..."`. Otherwise `PICK stage1 MODE`, pass each `calls[i]` to
AskUserQuestion unchanged. Typed "Other" text is `--text`. Sub-tasks (`PICK stage2`) only when the user asks for them.

### 2. Offer
`FAST offer MODE "Category" ... --project FOLDER --servers A,B,C`. The servers are the X of every `mcp__X__` tool you can see or
load in this session, names only; for an app connector whose X is an id (UUID), pass the connector's name instead, and tell the user any
`connectors_unknown` stay on. `keep_not_found` in the apply result: say those names were not found. Say in at most 4 lines what goes off and on (`turn_off`, `turn_on`; built-in skills as a count with 3
names) and that hidden connectors stay linked to the account. Then pass `ask` to AskUserQuestion unchanged: 8 verified items at most, never
padded. The pick is the approval for the whole switch; say so. A question about the brain folder may come with it: its answer (the label, or the typed folder path) goes to `--brain`. `web_search` not null: step 4 of `PICK_FULL.md`, its rules apply.

### 3. Apply
`FAST apply --pick NAME ...` (one `--pick` per ticked item, none for "Add nothing"; `--keep NAME` for anything the user wants
left on; `--brain "ANSWER"`). Needs no second yes. Report from its output only: `changes`, `failed`, `conflicts`. Exit 1 is not a success.

### 4. What only the user can do
`user_steps`, in that order, one numbered line each with its link. Connectors can be hidden from here but disconnected only in the app.

### 5. Start
Follow `rules_now` from here on and begin the task in this session; the router names the team and the recipe. A `Second brain` part in it holds
this mode's style and notes: work that way, and save what you learn about the user as it says. Only when
`new_session_for` is not empty: say which items appear in the next session, and offer `/handoff` if the task needs them now.
