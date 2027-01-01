# 23. Full reference

**English** | [한국어](../ko/23-reference.md)

A tested setup and a short field guide for [Claude Code](https://code.claude.com/docs/en/overview): working rules, a guard for risky commands, token savers, templates and evals. Python standard library only; no Node, daemons or outside services.

**For** beginners, who get a safe setup right after install (`/start`, a check before vague requests, explained risk prompts), and experienced users, who save tokens while running multiple agents. [Beginner start](21-beginner-start.md) · [Chief orchestrator](22-orchestrator.md)

**In 30 seconds**
- One command adds short working rules (common ones plus a block for the current work mode), a Bash guard, test-output trimming and a few hooks to `~/.claude`, with a preview, `--check` and a clean undo ([13](13-install.md)).
- Hugging Face work follows the task size: license, `gated` and download size are checked before code, and weights or `trust_remote_code` wait for your OK ([22](22-orchestrator.md)).
- 22 short docs: the daily loop, CLAUDE.md, review, permissions, sessions, parallel work, MCP, tokens, then patterns for agent pipelines where code, not prompts, enforces the limits.
- Measured on/off (version 1.x, 9 coding tasks × 3 trials, Sonnet, hidden tests): with the kit 27/27 passed, without it 24/27; 24% fewer tokens and 11% lower cost per trial ([13](13-install.md#checked-and-not-checked)). Version 2.0.0 (14 tasks × 3): 42/42 against 41/42 passed, 7% more tokens and 3% more cost ([evals](../../evals/README.md)).
- Numbers appear only where they were measured, with the method ([20](20-evidence.md)). Tests, a docs checker and install/uninstall run in CI on macOS, Windows and Linux.

```mermaid
flowchart LR
    A[install.py] -->|rules, deny rules, hooks| B["~/.claude"]
    P[plugin] -->|hooks, agents, skills| B
    T[templates/] -->|copy into a project| C[your project]
    B --> S[every Claude Code session]
    C --> S
    S -->|logs| M[tools/: token report, guard replay, evals]
    M -->|evidence for changes| A
```

## Quick start
Needs Python 3, git and Claude Code ([install guide](https://code.claude.com/docs/en/setup)). On Windows type `py` where you see `python3`.

```bash
git clone https://github.com/nkangmin/claude-code-workbench
```
```bash
cd claude-code-workbench
```
Preview (writes nothing):
```bash
python3 install.py
```
Install (add `--lang ko` for Korean rules):
```bash
python3 install.py --apply
```
Check it later, or undo:
```bash
python3 install.py --check
```
```bash
python3 install.py --uninstall
```
Read [what it changes](13-install.md) first.

**Work modes** (opt-in, `python3 install.py --apply --modes`). Six modes: `default`, `coding`, `document`, `research`, `data`, `design`.

- `/coding`, `/document`, `/research`, `/data`, `/design` (or `/코딩`, `/문서`, `/리서치`, `/데이터`, `/디자인`) ask which task in two rounds of checkboxes (`/mode-pick`), recommend tools, show the plan and ask once before switching local skills, agents and plugins on or off. A switch uninstalls nothing. It also moves local skills that neither the mode nor the project calls for to `skills-off/` (not protected ones, `synced` or folders without `SKILL.md`). The picker searches the web only with `--refresh`, when you ask or when local results are thin. The plugin has the English names only; the Korean aliases come with `install.py --modes`.
- `/mode-default` (or `/기본`) returns Claude Code to a fresh install: added skills, agents, commands and the global `CLAUDE.md` are set aside, not deleted, and the next mode puts them back; plugins are turned off, and the ones a mode itself installed are uninstalled. The next mode again parks the local skills it does not call for. What it cannot turn off (claude.ai connectors, your own MCP servers) is listed in a panel above the prompt.
- `/mode-reset` undoes what the switches turned on, puts back the skills they parked and clears the mode. It never overwrites; `--dry-run` writes nothing. `/mode-undo` was removed.
- The picker also finds plugins in every local marketplace (up to 12 more per run) and shows cards with trust and login badges. Each has a lane: `auto` (official, in that marketplace's `plugins/` folder, no login or secret found; listed as included and covered by the one confirmation), `optin` (added only if you check it) and `manual` (any other marketplace: the install command is shown, never run). Discovery across other marketplaces covers plugin entries only, not their MCP servers or skills.
- A mode that parks some agents says so in one line of its rules, and the router's team suggestion for multi-part requests follows the mode.
- Each mode has a read-only checker: `code_map.py`, `doc_lint.py`, `research_ledger.py`, `data_profile.py`, `design_lint.py` (SVG, CSS, token JSON; in [templates/basic/.claude/skills](../../templates/basic/.claude/skills)).

**Mode bar** (desktop app, terminal and VS Code; the separate plugin `workbench-modebar`): [mods/workbench-modebar](../../mods/workbench-modebar) draws six icon buttons above the prompt. Labels follow `workbench-state/lang.json` (twelve languages, otherwise English; `workbench_lang.py set CODE` or `set auto` changes it). Items you turn off on a claude.ai page are listed as a row of links; pressing `Default` reopens a closed removal panel, and `Check removal` rescans and drops the rows that are gone. To try a copy without installing it: `claude --plugin-dir mods/workbench-modebar`.

The active mode is kept in `~/.claude/mode` (`default`, no mode block, when unset). `CLAUDE.md` holds only the common rules; a session hook adds that mode's block at startup, `/clear` and compaction, for both `install.py` (Korean if the installed rules are Korean) and the plugin, which adds the common rules too. Running `--apply` again updates an unedited rules block in place (an edited one is kept and `--check` says so); no `--uninstall` is needed.

**As a plugin** (macOS, Linux, and Windows with Git Bash; do not combine with `install.py`). Hooks, core rules, agents and skills:
```text
/plugin marketplace add nkangmin/claude-code-workbench
```
```text
/plugin install workbench@claude-code-workbench
```
```text
/plugin install workbench-modebar@claude-code-workbench
```

### What the plugin runs, and its limits
Hooks are Python 3 standard library scripts in [setup/hooks](../../setup/hooks), run locally. They make no network requests and start no server or daemon.

| Hook | What it does |
|---|---|
| Command guard (Bash, PowerShell) | Asks before commands that are hard to undo; never approves |
| Edit guard (edit tools) | Silent unless you set a scope; then denies edits outside it ([13](13-install.md)) |
| Output trim (Bash) | Rewrites a plain test, build or lint command, or an unbounded `git log`, `git diff`, `git show`, `docker logs`, `docker compose logs` or `kubectl logs` (these only when no new prompt would appear), to shorten its output. Answers "allow" only when your own allow rules already allow the plain command, no deny or ask rule matches and no organization policy is detected |
| Read guard (Read, Grep, Glob) | Refuses whole reads of large files (stricter for logs and data files) and match-all searches over dependency folders; refuses a duplicate read once (unchanged means same time, size and first and last 4 KB), and a highly repetitive, random-looking or long-line (base64, minified) file until given a limit; caps Grep output |
| Syntax check (after edits) | Checks the edited Python, JSON, Markdown, TOML (Python 3.11+) or XML (`.xml`, `.csproj`, `.props`, `.targets`, `.svg`) file and reports the error; off with `WORKBENCH_DISABLED_HOOKS=fastcheck` |
| Orchestrate guard (before edits) | Keeps denying an edit to a high-risk path (auth, payment, migration, deploy and similar) or the 3rd code file in a turn until there is a `PLAN.md`, approval or orchestrator run (a `PLAN.md` written right after a deny is held until you reply); tests and `PLAN.md` are exempt; off with `WORKBENCH_DISABLED_HOOKS=orchestrate` |
| Router (on each prompt) | Points plain-language prompts at `/idea`, `/fix`, `/check`, `/hf-models` or `chief-orchestrator`, also routes mode switches, going back to Default, the catalog and handoff in plain words, and notes once per session and target mode a prompt that fits another work mode (a one-word "yes" then switches); for work it recognizes, one `Flow:` line per kind names the size (L1 to L3), team, steps and done test; silent for slash commands and normal prompts; off with `router` |
| Originals guard (edits, Bash) | In the data, document, research and design modes, denies changing, overwriting or deleting a data or office file that was there before the session, and copies small originals first. A script that changed one is reported at once; `workbench_originals.py restore FILE` puts it back. Your own words ("edit the original") open it for that request only. Off with `originals` |
| Connector result trim (MCP) | Writes a long JSON result of a connector in a shorter table form with every value kept, only when unpacking gives the original back. Off with `mcptrim` |
| Second brain (start, prompt, end of answer) | Keeps the style, flows and memory of each mode in a folder you chose. Reads only the current mode's part at the start (at most 1.9 KB), adds a note that fits a request once per conversation, and writes request, changed files and result to the day's log without the model. Off with `brain` |
| Token use (on each prompt) | "Show my token usage" gives tables by mode, agent and day. "Set a token limit of 500k per day" warns once at 80% and once at 100%; it never stops work. Off with `usage` |
| Session notes (before edits) | Before `SESSION_NOTES.md` or `PROGRESS.md` is written over, the old version goes to `.claude/session-notes/` by date; ask for "old session notes" to find it. Writes by shell commands are not caught. Off with `notes` |
| Dispatcher (`workbench_dispatch.py`) | Runs the hooks of one event in one Python process (pre-bash 2 to 1, pre-edit 2 to 1, user-prompt 3 to 1, session-start 2 to 1); each hook still works alone and `WORKBENCH_DISABLED_HOOKS` is unchanged; `tools/doctor.py` warns if legacy and dispatcher entries both run |
| Session, prompt, compaction and failure notes | Add short text to Claude's context: working rules, vague-request check, context size, progress file, repeated failures |

- **High-risk commands the guard also asks about:** destructive SQL sent to a database client, `prisma migrate reset`, `alembic downgrade`, `terraform destroy`, `kubectl delete`, `docker system prune -a`, deploy commands (`vercel --prod`, `kubectl apply`, `helm upgrade` and similar), database resets, package publishing, secret-key file reads, environment dumps, printing a secret variable (`echo $API_TOKEN`), `kubectl drain`/`cordon` and recursive `gsutil rm`. It does not see SQL read from files or code run by an interpreter.
- **Reads:** the session log, your Claude settings files (for the allow rules and working rules) the project's progress file, `.claude/pitfalls.md` (only in a folder you trusted in Claude Code) and `.claude/edit-scope.json`. Nothing is sent anywhere by the hooks.
- **Writes:** small state files in `~/.claude` (deleted after 14 days), and full test output in a private log in the temp folder.
- **Network:** only if you use `/hf-models` or the agents: public Hugging Face API searches with `curl`, and web pages through Claude Code's own tools and permissions.
- **Known limits:** Bash writes bypass the edit hooks; a `PLAN.md` that Claude writes itself counts as a plan; the progress file after compaction is added only for trusted projects.
- **Turn off:** set `WORKBENCH_DISABLED_HOOKS` (for example `trim`), or uninstall the plugin.
- **Not a security boundary:** the guard catches mistakes; a rewritten command can get past it. Keep permission rules and the sandbox on ([04](04-permissions-sandbox.md)).

**For one project:** copy [templates/basic](../../templates/basic) into the project root and fill in the `<...>` lines.

## Mode status line

```bash
python3 install.py --statusline --apply    # six mode pills, the active one lit
```

It also shows the current task and short warnings (items left to remove, sign-in ending). It is a terminal CLI feature; the Desktop app did not run a custom status line when we tried it.

## What it looks like
Preview (`python3 install.py --agents`, paths shortened):
```text
  - add permissions.deny: Read(**/.env)
  - add PreToolUse hook (Bash): python3 "$HOME/.claude/hooks/workbench_guard.py"
  - copy agents/scout.md
  - copy skills/kit-init/SKILL.md
  - append rules to CLAUDE.md (en)
Dry run: nothing was written. Add --apply to install.
```
The guard on a risky command, and on the same words inside a commit message:
```text
git push origin +main                     -> ask: "Workbench guard: force push"
git commit -m "never rm -rf or cat .env"  -> allowed (quoted text is data)
```

## What a mode button does
1. You pick the kind of work once. 2. Built-in skills and plugins that do not fit are turned off, and connectors that do not fit are hidden from sessions on this computer. 3. At most 8 verified tools are suggested; picking applies them at once. The Default button undoes it.

Only the app can disconnect a connector from your account, so you are pointed to its connectors page. This flow was tested against a pretend `claude` command, not yet inside the desktop app.

## A second brain per mode
The first mode button asks where to keep the brain folder: Documents, a cloud folder, an Obsidian vault or a path you type. Obsidian and VS Code are not needed; the files are plain Markdown and open there as they are. Each mode has its own style, `flows/`, `memory/` and a daily `log/`; what is in `default/` holds for all. A brain made earlier in Documents, a vault or a cloud folder is found and offered first.
- Say "from now on write units in tables" and it is stored. "Show my brain" works too.
- Text that looks like a password or key is not stored, and is removed from the log. Something may slip through, so think before choosing a cloud folder.
- Changed or forgotten notes are kept in `archive/`, never deleted.

## The library
[setup/library](../../setup/library) holds steps per kind of work and the original texts of public skills. They are read one at a time when needed, so they add nothing to a normal conversation. Sources and licenses: [THIRD_PARTY_NOTICES.md](../../THIRD_PARTY_NOTICES.md).
```bash
python3 setup/library/playbook.py list data
python3 setup/library/playbook.py find document "review a report"
python3 setup/library/playbook.py show data:clean
```

## What is in the box
| Folder | What it is |
|---|---|
| [setup/](../../setup) | What `install.py` puts in `~/.claude`: rules (`CLAUDE.en.md`, `CLAUDE.ko.md`) and [hooks](../../setup/hooks); also the plugin root (its agents and skills are copies of templates/basic, kept equal by a test) |
| [templates/basic](../../templates/basic) | Any project: short `CLAUDE.md`, safe `settings.json`, chief-orchestrator, scout, architect, implementer, debugger, reviewer, web-reader and guide agents ([22](22-orchestrator.md)), `/start`, `/safe-ask`, `/orchestrate`, `/handoff` and `/kit-init` (writes a short CLAUDE.md with commands it actually ran), and `/hf-models` (find, compare and load Hugging Face models), `/idea` (plan a rough idea), `/fix` (fix an error and prove it) and `/check` (review changes before saving) skills, plus the work-mode commands `/coding`, `/document`, `/research`, `/data`, `/design`, `/mode-pick`, `/mode-default` and `/mode-reset` |
| [templates/agent-pipeline](../../templates/agent-pipeline) | Multi-agent pipelines: role agents, code veto, JSON handoff, unattended runs |
| [templates/high-risk](../../templates/high-risk) | Money, orders, migrations and deploys: dry run by default, typed confirmation, limits enforced in code |
| [tools/](../../tools) | Measure and check: setup health audit, diagnostics, token report, guard replay, session replay, eval runner, copy sync, docs checker |
| [evals/](../../evals) | 9 small coding tasks (5 hard) with hidden tests, plus 5 onboarding, L1, L2 and L3 [scenarios](../../evals/README.md), for comparing setups |
| [docs/en](../../docs/en), [docs/ko](../../docs/ko) | The guide, in English and Korean |
| [tests/](../../tests) | Unit tests for all of the above |

Check where tokens go (read-only): `python3 tools/diagnose.py --days 7`; add `--tuning-plan` for only the recommendations about this kit's settings and habits, each with the number behind it. In a clone of this repository, `python3 tools/plan_check.py PLAN.md` prints one edit scope per part and fails if parts that may run together own the same file. Draft a `.claude/pitfalls.md` from recurring failures (counts only; the session hook adds that file in a trusted folder, at most 1,500 characters; only sessions run inside `--project DIR` count, default the repository holding `--out`, or all with `--all-projects`): `python3 tools/pitfalls.py`. Check the setup's health (read-only; exit 1 on a failure): `python3 tools/doctor.py`. After editing agents or skills in `templates/basic/.claude`: `python3 tools/sync_copies.py --apply`.

## Find what you need
| Problem | Read |
|---|---|
| Claude builds the wrong thing or says "done" too early | [01](01-daily-workflow.md), [03](03-review-and-verification.md) |
| Rules in CLAUDE.md get ignored, or the file keeps growing | [02](02-writing-claude-md.md), [11](11-hook-guard.md) |
| Too many permission prompts, or worried about what runs unattended | [04](04-permissions-sandbox.md) |
| Losing work between sessions, or one session got too long | [05](05-sessions-handoff.md) |
| Several changes at once, or one change over many files | [06](06-parallel-work.md) |
| Connecting a database, tracker or browser | [07](07-mcp.md) |
| Which model should coordinate, and which agents and models for easy, medium and hard tasks | [12](12-model-selection.md) |
| Hitting usage limits or long sessions get slow | [10](10-token-saving.md) |
| A dangerous command ran, or might | [11](11-hook-guard.md), [13](13-install.md) |
| Building agents that must not overrule hard limits | [14](14-agent-organization.md) → [19](19-unattended-runs.md) |

## Documents
**Everyday use**
| # | |
|---|---|
| 01 | [The daily loop: plan, change, check, commit](01-daily-workflow.md) |
| 02 | [Writing CLAUDE.md](02-writing-claude-md.md) |
| 03 | [Review and verification](03-review-and-verification.md) |
| 04 | [Permission modes, auto mode and sandbox](04-permissions-sandbox.md) |
| 05 | [Sessions: resume, fork and hand off](05-sessions-handoff.md) |
| 06 | [Working in parallel](06-parallel-work.md) |
| 07 | [MCP servers: when and how](07-mcp.md) |
| 08 | [Skills (slash commands)](08-skills.md) |
| 09 | [Memory](09-memory.md) |
| 10 | [Saving tokens and managing limits](10-token-saving.md) |
| 11 | [Hook guards and permissions](11-hook-guard.md) |
| 12 | [Choosing models and agent teams](12-model-selection.md) |

**Setup**
| # | |
|---|---|
| 13 | [One-command user-wide setup](13-install.md) |

**Agent pipelines**
| # | |
|---|---|
| 14 | [Agent organization and role separation](14-agent-organization.md) |
| 15 | [Passing JSON between steps](15-json-handoff.md) |
| 16 | [A veto decided by code](16-code-veto.md) |
| 17 | [Filter with code first, call only the agents you need](17-code-first.md) |
| 18 | [Delegating work to other AI tools](18-other-ai.md) |
| 19 | [Unattended runs, work logs and safe publishing](19-unattended-runs.md) |

**Reference**
| # | |
|---|---|
| 20 | [What this is based on](20-evidence.md) |
| 21 | [Beginner start in 5 minutes](21-beginner-start.md) |
| 22 | [The chief orchestrator](22-orchestrator.md) |

**Reading order** New to Claude Code: 01, 02, 03, 04, 12, 13, 10. Building agents: 14–19. Doubting a claim: 20.

## Core principles
1. **Code decides what passes; the model uses judgment.** A rule that must never break does not live only in a prompt.
2. **If there is nothing to ask, don't call the model.** Code handles calculation, collection and waiting.
3. **Grant only what the role needs.** Narrow the model, tools and readable files.
4. **Text from outside is data, never instructions.**

## Caveats
- Measured on one machine unless stated. The quality effect of the rules and hooks is not proven yet; [evals/](../../evals) is the start of that.
- Claude Code itself was run on macOS only; Windows and Linux are covered only by unit tests in CI, which runs after a push; the latest changes have not run there yet.
- CLI flags and settings change between versions. `python3 tools/check_docs.py` checks the docs against your installed `claude --help`.

## Contributing
See [CONTRIBUTING.md](../../CONTRIBUTING.md) and [CHANGELOG.md](../../CHANGELOG.md). Maintainer notes are in [docs/maintainers](../../docs/maintainers). To publish changes to this repository: `python3 tools/release.py "what changed"` (commit, full-history secret scan, push only if clean).

## License
[MIT](../../LICENSE)
