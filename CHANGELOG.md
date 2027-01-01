# Changelog

Versions follow the plugin version in `setup/.claude-plugin/plugin.json`. Dates are when the change was pushed.

## 4.3.5

Fixed (audit of the six modes: steps that said done but were not):
- `apply --dry-run` changes nothing and keeps the offer.
- A record left by the old wrong-file bug no longer lets a reset delete the user's own MCP server.
- Default, mode-reset and a switch by words bring back the built-in skills and connectors an earlier switch hid.
- `verify` fails on an unreadable record; `toggle` refuses a parked skill and keeps the user's own override value.
- The offer lists the MCP servers and skill copies it will remove; `--keep` names not found are reported.
- A server that needs an unset variable is not added; no sign-in step for an item that failed.
- Recipes print real paths; mode skills use `python3`.
- Fixed: a mode switch saved MCP servers (context7) in `~/.claude/.claude.json`, which the app never reads, and reported success.
- Fixed: sequential-thinking was offered as a tick box but only gave a link; it is now installed (`npx`, version 2.2.2).

- **Default leaves the global `CLAUDE.md` alone.** It is no longer set aside as `CLAUDE.md.off`. (The 4.3.4 notes listed this, but the code ships here.)
- **First run:** no mode button is lit until you pick one.
- **Second brain in your language:** folder and file names for all 12 button languages. A brain that exists keeps its names.
- **One language:** the language found at the first message (or set by you) is used for every later message.
- **Library:** 253 more documents for data, research, document, coding and design work, from knowledge-work-plugins, claude-scientific-skills, Deep-Research-skills and claude-plugins-official, word for word with their licenses. Read on demand. Scripts, hooks and MCP servers are not copied; one PubMed reference that trips the publish secret scan is left out.
- Not measured with `tools/eval_run.py`.

## 4.3.4

- **Removed** 14 upstream texts the workbench never pointed to: caveman `cavecrew`, `caveman-explore`, `caveman-review`, `caveman-commit`, `investigate-first`, `lean-build`, `migration`, `surgical-patch`, `verify-and-stop`; pstack `automate-me`, `correct`, `recall`, `reframe`, `comment-sicko`.
- **Docs** no longer say caveman-style replies are unused. Not measured.

## 4.3.3

- **Subagents** get the smallest-change rule (coding mode) and compressed replies.
- **UI edits** are checked for a few design mistakes (alt text, blocked zoom, removed focus outline and more).
- **After a compaction** the edited project files are listed again.
- Not measured with `tools/eval_run.py`.

## 4.3.2 (2027-01-02)

- **Larger labels** on the six mode buttons.
- **Compressed replies are on by default** in every mode but Default. Off: `WORKBENCH_DISABLED_HOOKS=caveman` or say "normal mode".
- **Compaction offer:** from about 100k tokens the panel asks whether to compact, with a Compact and a Later button.
- **Smallest-change rule** from ponytail is part of coding mode, with `shortcut:` comments, its debt list and a PR flow. The separate ponytail plugin is no longer needed.
- **Coding mode** points to impeccable for screen states and accessibility.
- The new rules were not measured with `tools/eval_run.py`.

## 4.3.1 (2027-01-02)

- **New look of the six mode buttons:** colored icon tiles, the selected mode in its own color, no outer box, and two rows of three in a narrow window.
- **The icon is part of the button** in the desktop app from Claude Code 2.1.337; on older versions it stays beside the button.
- **Known:** one button test cannot run on Claude Code before 2.1.337, which refuses an icon in a button. `claude plugin test`: 18 of 18 pass on 2.1.358, 17 of 18 on 2.1.332.

## 4.3.0 (2027-01-01)

- **One name:** everything is called `workbench`. Earlier names are gone from files, texts and commands, and so is the code that moved an install made under an earlier name. Such an install has to be removed by hand before `install.py --apply`.
- **Recipes:** the steps per kind of work are opened with `setup/library/recipe.py`.

## 4.2.0 (2027-01-01)

- **One plugin:** the buttons are part of `workbench` (`setup/hooks/register.tsx`, their test is next to it). One install brings everything.

## 4.1.0 (2027-01-01)

- **For everyone, in their language:** English is the default everywhere. The language is found once (Claude's `language` setting, the system language, then the first message) and stored; `workbench_lang.py set CODE` or a plain sentence changes it. Buttons and the removal panel speak twelve languages; questions come in English or Korean, and Claude translates them for other languages. Guard messages no longer mix Korean and English.
- **Mode buttons (fix):** on Claude Code 2.1.332 the buttons were not drawn, because a button there may hold only text. The icon now stands beside the button. `claude plugin test`: 16 of 16 failed before, 16 pass now.
- **Brain on Windows (fix):** a folder without a drive letter, or inside Windows or Program Files, is refused like `/etc` on other systems.
- **Tests (fix):** one test failed on macOS and Linux, and four on a computer set to Korean; 5 failed before, 0 now. Failed tests are named on the GitHub page of a run (`tools/ci_failures.py`).
- **Lost counts on Windows (fix):** when several agents edited at once, a lock file that was just being deleted made a hook go on without the lock, and an edit could go uncounted (7 of 8 in a run on GitHub). It now waits for the lock.
- **Six brain folders:** the Default mode has its own folder, which also holds what applies in every mode (before: `common`). A brain that already exists in Documents, a vault or a cloud folder is offered first.
- **New README** for people who do not code; the former one is `docs/en/23-reference.md`.
- **Second brain per mode:** the mode button asks once where to keep a folder of plain Markdown notes (Documents, a cloud folder, an Obsidian vault or any path). Each mode gets its own style, flows, memory and daily log; the mode's style and note titles are read at the start (at most 1.9 KB), a fitting note when a request matches it. The log is written by a Stop hook without the model. `workbench_brain.py`.
- **`/toggle`:** turns single skills, plugins and connectors on or off by name, lists what was not used for 30 days, and undoes. Rules the user wrote are never removed; a connector is hidden from Claude, not disconnected. Team recipe: shapes, majority checks and a stop rule, adapted from revfactory/harness. Token effect: not measured.
- **Library:** `setup/library` holds steps per kind of work for the five work modes and 857 files from 23 public skill projects, word for word with their licenses (`THIRD_PARTY_NOTICES.md`). `recipe.py` finds and shows one at a time. `tools/vendor_library.py` checks the copies.
- **Recipes:** `team`, `match` and `trust`; review, audit, edit and verify extended from oh-my-claudecode, ECC and wshobson/agents. The design audit verdict is computed by `setup/library/design-audit/verdict.py`.
- **Flow:** `workbench_flow.py` reads a request and names size, team, steps and done test in one line per kind of work. Code for payments, sign-in or migrations is always L3.
- **Originals guard:** data and office files that were there before the session cannot be changed, overwritten or deleted without your words; changes by scripts are reported and can be undone.
- **Approval scope (fix):** a "yes" to one risky edit opened every other risky path in the session. It now covers only the risk that was asked about.
- **Mode switch in two commands:** `fast_switch.py offer` and `apply` replace the eight steps; built-in skills and connectors that do not fit are hidden and come back with Default; at most 8 suggestions. The old steps are in `PICK_FULL.md`.
- **Less text in the conversation:** `stash.py` keeps long output in a file; `workbench_mcp_trim.py` shortens connector JSON without losing a value.
- **Token use:** `workbench_usage.py report` shows tokens by work mode, agent and day; `budget 500k` warns at 80% and 100%. Modes are recorded from now on, earlier work is listed as unrecorded.
- **Session notes:** writing over `SESSION_NOTES.md` or `PROGRESS.md` keeps the version before in `.claude/session-notes/`.
- **Checkers:** `diff_audit.py`, `data_profile.py --compare`, `doc_lint.py --style`, `design_lint.py --taste`.
- **Rules inside the plugin:** the working rules ship in `setup/library/instructions.ko.md`; a short form is added at session start unless your `CLAUDE.md` already has them.
- **Command guard:** also asks before `docker volume rm`, `docker compose down -v`, `find ... | xargs rm`, `crontab -r` and `npm run deploy`.
- The orchestrator prompts grew by about 330 bytes each. Effect on tokens and pass rate: not measured (no `tools/eval_run.py` run).
- `/check` also tries the change with a wrong input and a repeated action; `/fix` tests the user's suggested cause before using it and suggests a check for repeated mistakes.
- Review fixes: a plugin with non-inline MCP servers, a repeated name or a marketplace without a recorded Anthropic GitHub source is never auto-applied; ownership lists are combined and `*`/`{a,b}` globs work; more key-like file names are hidden by diagnose.

## 4.0.0 (branch `control-upgrade`, not released on `main`)

- **Discovery:** the picker also searches the plugin entries of every local marketplace (not their MCP servers or skills), up to 12 more, and takes free text. Lanes: `auto` (official, `./plugins/` folder, no login or secret found), `optin` (only if checked) and `manual` (other marketplaces: command shown, never run). Cards show trust and login badges; unknown connectors get a generic card. Web results are cached only with https URLs and bounded size.
- **Local skills:** a mode switch parks skills that neither the mode nor the project calls for in `skills-off/` (not protected ones, `synced` or folders without `SKILL.md`); undo restores them.
- **Plugin skill names:** English only, so Korean aliases no longer collide. They still come with `install.py --modes`.
- **Modes:** one line names parked agents; the router's team suggestion and the repeated-failure advice follow the mode. "기본 모드로 바꿔" goes to Default.
- **Read guard:** the duplicate-read check also hashes the first and last 4 KB of the file.
- **Smaller prompts:** the Hugging Face procedure lives in `hf-models`; the orchestrator prompts keep the gates.
- **Tools (repository only):** `tools/plan_check.py` checks `PLAN.md` file ownership, with the logic shared with the orchestrate guard; `tools/diagnose.py --tuning-plan` gives recommendations from counts, tool names and file base names; `tools/release.py` skips only reviewed old test matches, by blob and rule.

## 3.0.0 (2026-12-22)
- **Mode bar layout:** six buttons spread across one row, with the current task, a `해제 대기 N` badge that reopens the removal panel, a sign-in warning and a reload button. The status line adds the same warnings and fits the terminal width.
- **Default:** connectors are read before the reset, so the removal list is written once. Backups of removed MCP configs are limited to your Windows user (a note is shown when that fails).
- **Smaller prompts:** orchestrator, `/orchestrate` and `CLAUDE.*.md` shortened, with size limits in the tests.
- **`tools/diagnose.py`:** inline-index hits, subsumed-range blocks, stop-gate blocks per mode, orchestrate triggers and the prefix size.
- **Default parks everything you added:** skills (except the mode skills), agents, commands, `CLAUDE.md`, `statusLine` and `autoCompactWindow` are moved aside and recorded, never deleted, and the next work mode puts them back. Plugins you installed are turned off and come back on too. Existing files and newer settings are never overwritten; a conflict keeps its record and exits 1. Your own MCP servers stay and are listed as manual. While Default is on, the hooks add no rules or advice (safety checks stay), and `install.py` and the doctor accept parked items.
- **Default removes what a mode installed:** a plugin a mode newly installed is now uninstalled (`--scope user`, data kept), not only disabled; `verify` fails while one is left. Plugins you installed yourself are never removed.
- **Recommendations:** more trusted entries for Coding, Document, Data and Research; a sub-task with fewer than 4 relevant items is marked for web supplement.
- **Design mode:** `/design` / `/디자인`, a sixth mode button, `design_lint.py`, 8 design categories in the picker.
- **Recommendations:** matched per sub-task across plugins, MCP servers, external and local skills; Notion only when `노션` is picked; official web finds are listed for manual install.
- **Fixes:** a picked plugin that is installed but off is turned on; an already-on pick stays on; a failed state read keeps restore records and fails `verify`; `@synced` entries are reported as needing removal in the app; Default clears `active-task.json`.
- **Default is a fresh install:** it turns off every plugin (`@synced` ones too) except `@builtin`, the `@inline` mode bar and `workbench`.
- Removed `/mode-undo`: Default (`/mode-default`) restores the baseline. Its engine files moved to `skills/mode-default/`, upgrades remove the old files, and plain-language undo or reset now goes to Default.
- **Button icons:** each button has an inline icon; the current mode's icon glows and a press lights it at once. The status line shows matching marks. `tools/doctor.py` no longer calls recorded parked agents orphans on an install made under the earlier name. The bar appears once the session starts: the desktop app's new-session screen has no session for a mod to draw in.
- **4-layer mode switch:** `mode_backup.py` now switches plugins (including `@synced`), MCP servers, external skills and local skills/agents, and `/mode-undo` and Default restore all of them. New `verify` command shows before and after per layer. Stored MCP configs are never printed. The workbench plugin is never turned off.
- **Picker flow:** eight steps with language check, sub-task, a login renewal offer (`auth_check.py`), automatic `SESSION_NOTES.md` and a new-session hint. "Official" badges require a matching host or npm package.
- **Button labels:** `Default Coding Document Data Research` (mod and status line, English only).
- **Tool matching:** after the checkbox picker, `tool_matcher.py` proposes plugins listed in the local official marketplace (Anthropic-written preselected, third-party only when checked). A cancelled or failed apply no longer saves the recent combination.
- **Mode buttons:** five buttons above the prompt.
- **Default mode and picker:** no mode file now means `default` (no mode block, stop gate off). `/기본` / `/mode-default` reset; `/코딩` `/문서` `/데이터` `/리서치` open a two-stage checkbox picker (`skills/mode-pick`).
- **Mode status line:** `install.py --statusline` shows the five work modes with the active one lit (terminal CLI).
- **Leftover cleanup:** `python3 install.py --clean-legacy [--apply]` removes hook copies that run beside an enabled plugin (dry run by default, files go to `backups/`).
- **Plugin renamed to `workbench`:** install as `workbench@claude-code-workbench`; skills and agents are `workbench:…`. Uninstall the previously installed kit plugin first, or hooks run twice.
- **Mode backup:** `judge()` restores protected items stranded in `*-off/`; new `mode_backup.py live-cards [--lang] [--html [OUT]] [--open]` shows the real on/off state from any folder.
- **Catalog:** new `catalog_render.py` CLI (`--live`, `--demo`, `--mode`, `--claude-dir`, `--lang`, `--html`, `--open`) and an upgraded HTML dashboard (header, search, two-row filters, copy button); `tools/catalog_view.py` is a thin wrapper. The `/start` tip and docs now use the portable `live-cards` command. `catalog.json` agent modes match `mode_backup.AGENT_POLICY` (parity test); dashboard counters equal the rendered cards and the active mode shows in the top badge (also `render-cards --html`). `catalog_view.py` shows the real state by default, `--demo` shows sample statuses and `--mode coding` previews a switch.
- **Dispatcher:** new `workbench_dispatch.py <event>` runs the hooks of one event in a single Python process (events `pre-bash`, `pre-edit`, `user-prompt`, `session-start`). Processes per event: pre-bash 2 to 1, pre-edit 2 to 1, user-prompt 3 to 1, session-start 2 to 1. The individual hooks still work standalone and `WORKBENCH_DISABLED_HOOKS` is unchanged. `tools/doctor.py` warns if both the legacy entries and the dispatcher entries run.
- **Orchestrate guard:** new `workbench_orchestrate_guard.py` (disable name `orchestrate`) denies an edit to a high-risk path (auth, login, payment, migration, schema, deploy, security and similar) or the 3rd distinct code file in one turn, and keeps denying until a plan, approval or orchestrator run exists: a `PLAN.md` that already existed counts, but one written after the stop or in the current turn is held until you reply (`denied_at`, `armed_at`); that hold re-arms the pending approval, so the next yes approves (no deadlock), and a `PLAN.md` Claude writes in turn 1 no longer bypasses the guard, a `chief-orchestrator`/`architect` call appears after the deny, or you say yes. A new L3 prompt re-arms it. A dispatched subagent is allowed when its session (or the parent transcript of a `subagents/` run) shows an orchestrator call after the arm. `PLAN.md`, `PROGRESS.md`, `SESSION_NOTES.md` and tests are exempt; any error allows the edit.
- **Router:** new `workbench_router.py` (disable name `router`) points plain-language prompts at `/idea`, `/fix`, `/check`, `/hf-models` or `chief-orchestrator` (L3 first, now also live trading, concurrency and security/permission work), and once per session and target mode notes that the prompt fits another work mode. A short yes approves; `go fix auth.py` does not. Silent for slash commands and normal prompts. Plain-language mode switch, undo/reset, catalog and handoff requests get a one-line directive; a one-word "응"/"yes" confirms a mode switch the router offered (`pending_mode`); `asking()` no longer treats "how do I implement X?" as a change request. The command is OS-aware (`python` on Windows); the switch directive uses `plan-mode --save-plan` then `render-cards --plan` (one plugin scan); undo and reset are separate routes.
- **Per-mode agents:** coding keeps all three coding agents on; data keeps `implementer` and `debugger`; document keeps `implementer`; research moves all three to `agents-off/` in the plan the user confirms. `plan-mode` takes `--out FILE` or `--save-plan` and never writes into the project.
- **Compact progress file:** injected after compaction only for trusted projects.
- **In-place upgrade:** `install.py --apply` over an older install also updates an unedited rules block in `CLAUDE.md` (language kept unless `--lang` is given); a hand-edited block is kept with a note. `/clear` now resets the orchestrate and router state of that session. Saved `mode-plan.json` files are cleaned by the 14-day sweep.
- **Audit fixes:** parallel subagents no longer lose guard state (lock file) and a failed state save still denies; ordinary files such as `OrderSummary.tsx` are no longer denied by the path check; implementer subagents are not stopped on the third file of a turn; a pending approval survives compaction. The installer now refuses a non-UTF-8 or read-only `CLAUDE.md`/`settings.json` before writing anything, ignores marker text quoted in prose, replaces its own hooks in place when run from another Python, and re-adopts an install whose manifest was lost. Mode switching records only plugin toggles that succeeded, refuses a stale plan, matches keywords on whole words, and the catalog matches cards by kind and official marketplace.
- **Known limits:** Bash writes bypass the edit hooks.
- **One-call mode commands:** `mode_backup.py` adds `plan-mode`, `apply-plan`, `undo-plan`, `reset-exec` and `render-cards`, all with `--dry-run`. Plugin toggles use `--scope user` only and never uninstall; OAuth sign-ins, claude.ai web toggles and non-user scopes are listed as `manual_only`. `WORKBENCH_CLAUDE_BIN` replaces the `claude` executable for tests. Installs and enables take effect in a new session.
- **Catalog cards:** `catalog.json`, `catalog_render.py` and `tools/catalog_view.py` show vertical terminal cards or a self-contained HTML page with no network use (`python tools/catalog_view.py --html OUT [--lang ko|en] [--open]`). The terminal cannot show raster images.
- **Edit guard:** new `workbench_edit_guard.py` (disable name `editguard`), silent unless `WORKBENCH_READONLY=1`, `WORKBENCH_OWNED_FILES` or `.claude/edit-scope.json` is set; then edits outside the scope, and Claude settings files, are denied. It finds `.claude/edit-scope.json` by walking up from the current folder (to the `.git` root) when `CLAUDE_PROJECT_DIR` is unset; the deny list is case-insensitive, globs cover everything below a match, a glob without `/` (`*.pem`) matches at any depth, and while a scope is active `.claude/hooks/**` and `.claude.json` are locked too. It is one session-wide scope, not one per parallel implementer, and shell commands can still write.
- **Syntax check:** also TOML (Python 3.11+) and XML (`.xml`, `.csproj`, `.props`, `.targets`, `.svg`; files with a DOCTYPE or ENTITY are skipped).
- **Read guard:** refuses whole reads of opaque files over 12 KB (random-looking bytes) and non-source files over 12 KB that are mostly unbroken runs of 200 or more characters (base64 on one line, hex dump, minified bundle); line-wrapped base64, xxd and minified code with many spaces still pass.
- **Guard:** also asks before printing a secret variable, reading `.pfx`, `.p12`, `.jks`, `.kdbx`, `.envrc` and `service-account*.json` files, `kubectl drain`/`cordon` and recursive `gsutil rm`. Token-count and budget names (`MAX_TOKENS`, `TOKEN_LIMIT`) no longer ask. Also caught: nested `$( )` and backticks, lowercase secret names, PowerShell `[Environment]::GetEnvironmentVariable`, unquoted heredocs, `> >(cmd)`, `/dev/fd/1` and `$env:X | Write-Output`. Known misses: assignment indirection (`v=$TOKEN; echo $v`), `${!name}` and `declare -p`.
- **Trim hook:** caps long output of unbounded `git log` and `git diff` (also `git -C <path> ...`), `git show` (unless `--stat`, `--name-only`, `--no-patch`, `-s` or `REV:file`), `docker logs`, `docker compose logs` (unless `--tail` or `-f`) and `kubectl logs`, only when your permission rules already allow the command or the mode is `auto` or `bypassPermissions`.
- **State files:** the session hook deletes the hooks' per-session files older than 14 days. Trim logs older than 14 days in the system temp folder are deleted too (once a day; only `workbench-(head|tail)?<16 hex>.log` regular files), so the full log of a long git diff stays there up to 14 days (mode 0600).
- **Pitfalls:** `.claude/pitfalls.md` (at most 1,500 characters) is added at session start and after compaction; `tools/pitfalls.py` drafts it from local logs (`--project DIR`, default the repository holding `--out`, keeps only sessions run inside DIR; `--all-projects` scans everything). The file is added only if the project or a parent has `hasTrustDialogAccepted` in the Claude config; links or hardlinks leaving the project and a relative or in-project `CLAUDE_CONFIG_DIR` are refused; silent in a fresh clone. The progress file after compaction now also refuses links out of the project and hardlinks (the file is now read only in a trusted project).
- **Context note:** after three failures in a row the early warning suggests `/handoff` then `/clear` instead of `/compact`.
- **`tools/diagnose.py`:** adds reread tax and handoff cost, and routing and parallelism. "subagent calls by model" is now "subagent API replies by model".
- **Work modes:** `/coding`, `/document`, `/research`, `/data`, `/mode-undo`, `/mode-reset`, installed with `install.py --apply --modes`. The backup, undo and reset engine is now Python (`mode_backup.py`). Modes use a local preset and search the web only with `--refresh` (7-day cache). The separate guide plugin and the old fallback were not carried over.
- **Mode-aware rules:** `CLAUDE.md` from `install.py` now holds only the common rules and a marker. The session hook adds the block for the mode in `~/.claude/mode` (coding when unset) at startup, `/clear` and compaction, in Korean when the installed rules are Korean; plugin users get the common rules and the mode block. An older install keeps working; run `--apply` again (with the same options) to update an unedited rules block in place. `tools/diagnose.py` shows the active mode.
- **Mode helper scripts:** `--apply --modes` also installs `code_map.py` (coding), `doc_lint.py` (document), `research_ledger.py` (research) and `data_profile.py` (data).
- **`/mode-reset`:** takes `--dry-run`, `--include-orphans` and `--clear-cache`, reports orphans and conflicts and never overwrites; `/mode-undo` reverses a reset (a cleared cache is not restored).
- **Protected skills:** mode switches no longer move `/fix`, `/check`, `/idea` or `hf-models`; the skill listing marks protected names with the same case-insensitive match that moves use.
- **Read guard:** `.csv`, `.tsv`, `.ndjson`, `.har` and `.trace` files are held to the 8 KB limit in every mode; data mode adds `.sql` and `.json` and points to `data_profile.py`. Ranged reads still pass.
- **Stop gate (opt-in):** counts `.md`, `.txt` and `.rst` edits in document mode.
- **`tools/doctor.py`:** read-only health audit of the installed hooks, `autoCompactWindow` overrides, mode records and project secret safety (`--claude-dir`, `--project`, `--json`).
- **Orchestrator:** `/orchestrate` and `chief-orchestrator` list what never to do and the team for each work mode.
- **Syntax check hook:** `workbench_fast_check.py` checks each edited Python, JSON or Markdown file (disable name `fastcheck`).
- **Read guard:** also refuses one duplicate read of an unchanged range, and highly repetitive files without a limit.
- **Stop gate:** only a test, build, lint or script counts as verification.
- **Context note and nudge:** estimated replies between resets (`workbench_math.py`, `WORKBENCH_HANDOFF_COST`; not measurements) and one early warning from 40k; the failure nudge speaks once per streak and hands off to a fresh debugger.
- **Agent isolation (opt-in):** non-coding modes may move coding agents to `agents-off/`; `/mode-reset --include-orphans` restores unrecorded ones.
- **Diagnostics:** `tools/diagnose.py` adds "Quantitative efficiency"; fan-out stays capped at 4 implementers.
- **Removed:** the `directory/` lite plugin, its marketplace entry and its test.
- **Small tasks:** the session rules give L1 a short path (read once, edit, one test run, short report). Guards and verification rules are unchanged.
- **Vague-request hook:** also catches "improve performance" and "디자인 좀 바꿔줘".
- **Evals:** `check` commands run natively on Windows and POSIX (`{python}`, `{eval_dir}`, `--hidden-test`); `tools/eval_run.py` finds `claude` on Windows.
- **High-risk guard:** asks before destructive SQL sent to a database client, `prisma migrate reset`, `alembic downgrade`, `terraform destroy`, `kubectl delete`, `docker system prune -a`, deploy commands (`vercel --prod`, `kubectl apply`, `helm upgrade` and similar), database resets, package publishing, secret-key file reads and environment dumps. It does not see SQL read from files or code run by an interpreter.
- **`templates/high-risk/`:** dry run by default, typed confirmation for live runs, and order, total, rate and diff limits enforced in code.
- **`tools/diagnose.py`:** one read-only report on tokens, leak sources, hook activity and tuning advice (`--days`, `--json`).
- **`tools/sync_copies.py`:** check or copy `templates/basic/.claude` to `setup/`.
- **Rules:** `CLAUDE.en.md`, `CLAUDE.ko.md` and the session hook share the contract, L1 and L3 rules; a test keeps them together. L3 applies however small the change is. Both files gain "stay in scope" (KO: "범위를 넓히지 않는다"). Size of the `install.py` user rules per mode: EN coding 2606, document 2375, research 2403, data 2382; KO 1399, 1253, 1285, 1281 (budgets: EN under 2622, KO under 1417).
- **Skills:** new `/idea`, `/fix` and `/check` skills (plugin 2.1.0).
- **Hugging Face L2:** no code before license, `gated` and size are checked (with a `WebFetch` fallback when `curl` is refused), and the integration must not download weights on its own.
- **Trim hook:** also stops auto-allowing when it finds `managed-settings.d/`, a per-user MDM plist, a Windows policy registry value (HKLM or HKCU) or the server-managed cache `remote-settings.json`. A server policy not cached yet, a gateway and the registry seen from WSL are still not detected.
- **Env protection:** `scan.py --protect-env` adds `Read(**/.env)` to `.claude/settings.local.json` only after the user says yes; it refuses symlinks and broken JSON.
- **CI:** matrix ubuntu/macos/windows x Python 3.9/3.12 with an install smoke test.

## 2.0.0 (2026-12-14)
- **Chief orchestrator:** L0-L3 sizing by uncertainty, coupling, blast radius and cost vs benefit; new agents `chief-orchestrator` (sonnet), `architect`, `debugger`, `guide`; `searcher` became `scout`; `/team` became `/orchestrate`. Opus only for `architect` or `reviewer` on high-risk work. Parallel implementers get owned files, a do-not-touch list and a verify command; replies use five fixed keys; escalations are recorded in PLAN.md or PROGRESS.md. All agents have a turn limit and a reply limit.
- **Beginners:** `/start` (project and safety check), `/safe-ask`, a wider vague-request hook (a regex, it can miss), plain-language guard prompts. Coach mode now persists: `/start` turns it on, `/start off` turns it off, `WORKBENCH_COACH=1` or `0` overrides.
- **Hugging Face:** the chief orchestrator and `/orchestrate` route model, dataset and Space work by L0-L3; `/hf-models` extracts only the needed public API fields and checks more at higher levels; agents refuse unapproved weight downloads, `trust_remote_code=True` and plain `HF_TOKEN`; `/start` mentions both.
- **Trim hook:** more runners (vitest, jest, unittest, cargo, dotnet, msbuild, maven, gradle and others); success keeps a short tail, failure keeps key lines, the tail and the path of a private log. Not applied to watch modes, background or compound commands, or headless `claude -p` unless the command is already allowed or the mode is `auto` or `bypassPermissions`. In `default`, `acceptEdits` and `dontAsk` modes it answers "allow" for the rewritten command only when the plain one already matches your allow rule (project and local rules only in a trusted folder), no deny or ask rule matches and no `managed-settings.json` file exists; deny rules still apply to the rewritten command. Otherwise you may still be asked. It never auto-allows a command with quotes or glob characters (zsh glob qualifiers can run code), and in `dontAsk` it leaves a command it cannot allow unchanged. Server-managed and registry policies, and plists other than `/Library/Managed Preferences/com.anthropic.claudecode.plist`, are not detected. It rewrites the Bash tool only, not PowerShell.
- **Glob guard:** Claude Code already caps Glob at 100 paths; the read guard also refuses match-all patterns (`*`, `**`, `**/*`, `**/*.*`) in a folder holding dependencies or build output. The hook matcher is now `Read|Grep|Glob`.
- **Onboarding:** `/start` reports secret files git already tracks (with `git rm --cached` guidance; history still holds them, so replace the keys), shows the permission mode, warns about `bypassPermissions`, may offer `acceptEdits`, and does only the approved step.
- **Vague requests:** also catches wordings such as "이거 좀 손봐줘", "여기에 로그인 기능 추가해줘", "fix this", "add a new feature"; specific requests stay quiet.
- **Orchestration:** coupled edits stay with one agent, nothing is reread, replies use only the five keys and MCP payloads are kept small (a plugin cannot set `MAX_MCP_OUTPUT_TOKENS`; `install.py` does).
- **Tokens:** Grep content output is capped at 100 lines; lower read limit for logs, lock files and generated or build output, with a stronger message over 1 MB; context notes get firmer by tier; a nudge when the same command fails twice; `/handoff` overwrites and stays under 40 lines.
- **Guard:** a heredoc fed to an interpreter is now checked.
- **Installer:** also installs the session hook; symlinked `settings.json` and `CLAUDE.md` stay links; uninstall restores an otherwise unedited `CLAUDE.md` byte for byte.
- **Plugin:** hooks try `python3`, `python`, `py -3` (Windows needs Git Bash; Linux and Windows were not run locally, and CI in `.github/workflows/test.yml` has not run these changes yet); core rules are added at session start.
- **Evals:** `tools/eval_run.py` takes `--plugin-dir` and `--allow`. Two multi-file scenarios, `l2-checkout` and `l3-reserve`, bring `scenarios.jsonl` to 5.
- **Upgrading an install.py setup:** run `--uninstall`, then `--apply --agents`, so the new `Read|Grep|Glob` matcher and rules take effect.
- **Removed:** the `/document` and `/coding` commands (`setup/commands`, `templates/basic/.claude/commands`, and their `--agents` entries). They moved to https://github.com/nkangmin/claude-code-usage-line-mode (plugin `usage-line-mode`, installed with `claude plugin install usage-line-mode@claude-code-usage-line-mode`).
- **Removed:** the status line (`workbench_statusline.py`, `statusLine` setting), the `mods/` folder with the usage-line-mode plugin, and `install.py --mods`. The status line moved to https://github.com/nkangmin/claude-code-usage-line-mode.
- **Removed:** the `/toolkit` skill (`pick.py`, `switch.py`, `lang.py`, `find.py`), `toolkit.json` and its seed, and the `/기본` command. Account plugins can only be switched in the app window, so `/document` and `/code` now only read your connectors, plugins and skills and list what to turn on and off (connectors are switched with approval). The usage-line-mode mod and `--mods` stay.

## 1.7.0 (2026-12-05)
- **`/toolkit` switches by task kind:** `kinds` in `toolkit.json` groups skills, connectors and account skills by kind of work (for example `coding` and `docs`). `switch.py <kind> [--apply]` turns that kind's skills on and moves skills listed only under other kinds to `skills-off` (never `keep`), and prints the connectors and account skills to switch. A kind's first use runs find-skills searches for it first.
- Tested: `tests/test_toolkit_switch.py` (docs and coding plans, keep, unknown kind, apply and dry run). On one machine: coding kind adds code-review and systematic-debugging, docs kind adds technical-writing.

## 1.6.2 (2026-12-05)
- **Fix:** `/toolkit` ran `pick.py` from `~/.claude/skills/toolkit`, which does not exist for plugin or project installs; it now uses `${CLAUDE_SKILL_DIR}`.
- **Docs:** 08 describes the per-task run, trusted installs, Hugging Face and account skills.

## 1.6.1 (2026-12-05)
- **`/toolkit` covers account (claude.ai) skills:** they are a separate list from `~/.claude/skills`. It lists them with the app's skill tool, shows the add card for ones the task needs, and names the enabled ones the task does not use for the user to switch off in the app's settings (no tool switches them). Both lists are saved in the profile, and the report says which list each change is in.

## 1.6.0 (2026-12-05)
- **`/toolkit` now acts, not only records:** a rule line runs it when a new kind of task starts; it always searches with `npx skills find`, and `pick.py` marks results it may install without asking when `consent.install` is `trusted` (owner in `trusted_owners` or installs >= `min_installs`, default 10000; the audit stays on). It switches task connectors on and others off, suggests registry connectors that are not added yet, and for ML tasks picks Hugging Face models, datasets and Spaces into the profile. If nothing changes it says why for each kind.
- Tested: `tests/test_toolkit_pick.py` (parsing, trusted and ask policies, plugin copy equal). On one machine it installed python-testing-patterns, git-workflow-and-versioning and doc-coauthoring for repo maintenance.

## 1.5.0 (2026-12-05)
- **Compaction cap:** the compaction instructions in `setup/CLAUDE.en.md` and `setup/CLAUDE.ko.md` keep summaries to 400 words, with changed files as paths only (one summary in the kit's own session was about 20k characters).
- **`install.py --check`** reports `modelSettings.<model>.autoCompactWindow` values, which override the top-level `autoCompactWindow` (a per-model value wins). On one machine every model was set to `"auto"` (about 400K for 1M-context models), so a session grew past 300k tokens before compacting.
- **Docs:** "Full setup" section in 13 (what the repo installs and what stays personal: private CLAUDE.md lines, theme, notifications, `toolkit.json`, sign-ins); modelSettings note in 10.
- **`/toolkit`** names the app's built-in servers (Claude in Chrome, computer use), whose instructions are sent every turn; only the user can turn them off in the app's settings.

## 1.4.0 (2026-12-05)
- **`/hf-models`** (template, plugin and `install.py --agents`): finds, compares (up to 5 models: params, license, gated, downloads, updated) and gives loading code for Hugging Face Hub models. Uses Hugging Face MCP tools if connected, else the public API with curl; never asks for HF_TOKEN in chat; states the download size and waits for OK before downloading weights. Tested (sonnet, plugin, user settings off): "Korean sentiment, under 500M, commercial use" gave 5 candidates, dropped CC-BY-NC and no-license models with reasons, downloaded no weights; 18 turns, $0.35.
- **`/toolkit`** (template, plugin and `install.py --agents`): at the start of a task turns on the skills, plugins and connectors it needs and turns off the rest, within permissions asked once and saved in `~/.claude/toolkit.json` (toggle and connectors `auto` or `ask`, keep list, profiles per task kind). New installs are always asked one by one (no `-y`, no `--bypass-audit`). Not yet tested end to end.
- **Docs:** finding skills with `find-skills` and the `skills` CLI (audit on, read SKILL.md first, Node without admin rights) recommended skills and per-task tools in 08; recommended connectors in 07.

## 1.3.0 (2026-12-05)
- **Context note hook** (`UserPromptSubmit`): above 100k context tokens, and again at every 50k more, adds one line with the size, that every turn rereads it, and `/handoff` then `/clear` for a different task, otherwise bulky writes to a subagent and short command output. Silent below 100k; levels reset after `/clear` or compaction; `WORKBENCH_CONTEXT_FIRST`, `WORKBENCH_CONTEXT_STEP`, and `context` in `WORKBENCH_DISABLED_HOOKS`.
- **Rule line:** edit with the shortest unique anchor, give long writes (docs, many files) to a subagent, cap command output, suggest `/handoff` then `/clear` when an unrelated task starts.
- **Measured** (one machine, main-session logs): in the kit's own long session, 40.5% of context since the last compaction was the assistant's own Bash command text and 21.5% their output; across 156 sessions, Bash/Write/Edit inputs over 2,000 characters were 17.0% of logged characters, input above 100k tokens was 64.1% of input tokens, and the hook would have spoken on 89 of 606 prompts (14.7%).

## 1.2.0 (2026-12-05)
- **Read guard hook:** stops a Read of a text file over 20 KB without offset or limit and asks for a search and a range; `limit` reads it whole on purpose. Replay estimate 7.3% of tool-result characters on one machine; in a small test 150k and 194k tokens with it, 191k and 262k without.
- **web-reader agent** (sonnet): web pages come back as an answer of at most 10 lines with sources; one rule line points web reading at it.
- **tools/output_replay.py:** shows where tool output goes in your own main-session logs and estimates both savings.
- Not added: wrapping all Bash commands. Claude Code already saves large Bash output to a file with a 2 KB preview (tested), so the leak was reading that file back whole, which the read guard covers.

## 1.1.0 (2026-12-05)
- **Plugin:** the plugin now also ships the searcher, implementer and reviewer agents and the `/team`, `/handoff` and `/kit-init` skills (copies of `templates/basic`, kept equal by a test).
- **`/kit-init`:** writes a project CLAUDE.md of at most 15 lines from commands it actually ran; never overwrites an existing one.
- **Guard:** catches `git -C x push -f`, `+refspec` and remote-branch deletes, `stash drop`/`clear`, `branch -D`, `bash <(curl ...)`, `curl | python`, `dd of=/dev/...`, `mkfs`, `shred`, `shutil.rmtree`, `rsync --delete`, and secrets under absolute home paths, `.gnupg`, `.netrc`, Docker and `gh`. Quotes are parsed in one pass, `bash` or `-c` written only inside a heredoc body no longer forces a full check, and any command substitution (`$(`, backtick) outside single quotes does. False alarms on 2,331 real commands: 5.53% → 3.73%. Bypass corpus: 68 of 80 risky forms ask; 12 known misses listed. A fresh opus review found 8 regressions in a first draft; all are fixed and in the corpus.
- **Evals:** three more hard tasks (semver ranges, exact money parsing, atomic inventory); `eval_run.py --vanilla` runs without `~/.claude` for a kit on/off comparison; model comparison (haiku, sonnet, opus) recorded in docs 12.
- **Installer:** a file that already matched the template before install is no longer recorded as installed, so `--uninstall` leaves it; unknown manifest keys are ignored.

## 1.0.0 (2026-12-05)
- Repository layout: `setup/`, `tools/`, `templates/basic`, `templates/agent-pipeline`, `evals/`, Korean docs, plugin and marketplace, docs checker in CI.
- Task-sized agent teams: two rule lines, three agents, `/team`, `install.py --agents`, eight token-saving dispatch rules.

## Before 1.0 (2026-11-29 to 2026-12-05)
- One-command user setup with `--check` and `--uninstall`, Bash guard with replay, test-output trimming, nudge, compact and Stop hooks, token report, eval runner, agent-pipeline template, Windows support, docs 01-20.
