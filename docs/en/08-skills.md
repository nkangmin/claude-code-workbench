# 08. Skills (slash commands)

**What** Turn repeated procedures into `.claude/skills/<name>/SKILL.md` and run them as `/name`. The older `.claude/commands/<name>.md` still works; a skill folder can also hold scripts.

**How** ([skills](../../templates/agent-pipeline/.claude/skills))
- Frontmatter: `name`, `description`, `argument-hint`, `model`. Add `disable-model-invocation: true` to procedures that act (round, post-mortem) so only a person starts them. Arguments arrive in `$ARGUMENTS`.
- The body is a numbered procedure. Branch on script exit codes (e.g. 0 proceed, 10 repeat, 20 abort).
- End with an "Absolute rules" section. Start, stop, round, mode and post-mortem are each their own command. The post-mortem command only analyzes and executes no actions.
- Other tools read `.agents/skills/`; Claude Code does not, so keep the `.claude/skills/` copy as the source.
- For other tools, keep the rules in `AGENTS.md` and put `@AGENTS.md` in `CLAUDE.md` (an import) instead of a second copy.
- Check the config itself: broken frontmatter or a hook path that does not exist fails quietly. Linters such as [agnix](https://github.com/agent-sh/agnix) exist; the unit tests here cover the hooks.

**Example** Start of [round/SKILL.md](../../templates/agent-pipeline/.claude/skills/round/SKILL.md): numbered steps that branch on exit codes, then absolute rules.
```markdown
---
name: round
disable-model-invocation: true
description: One round of agent work
argument-hint: "[round]"
---
0. If `python3 scripts/usage_gate.py` exits with 10, stop.
1. Run `python3 scripts/engine_filter.py` and read `data/engine_plan.md`. Call only the listed agents. If there are none, finish.
...
## Absolute rules
- Never overturn a VETO or skip the check.
```
For any project, `/orchestrate` (size the task and propose agents) `/handoff` (handoff note), `/kit-init` (a short, verified project CLAUDE.md), `/hf-models` (find, compare and load Hugging Face models) are in [templates/basic](../../templates/basic).

**Finding skills** [vercel-labs/skills](https://github.com/vercel-labs/skills) (about 42k stars on GitHub) ships the `find-skills` skill and the `skills` CLI (registry skills.sh). It needs Node.js 22.20+.
- `npx skills find <query>` searches; `npx skills add <owner/repo> -s <skill> -g -a claude-code` installs globally into `~/.claude/skills/`; `npx skills update` and `npx skills remove` update and remove.
- The CLI runs a skills.sh security audit. Do not turn it off with `--bypass-audit`. `DISABLE_TELEMETRY=1` turns telemetry off.
- Read the SKILL.md before installing. Avoid `-y` for skills you have not read, even though find-skills' own instructions suggest `-g -y`.
- Every enabled skill or plugin adds its description to every session, so add few.
- Node without admin rights: download the official tarball from nodejs.org, check it against SHASUMS256.txt with `shasum -a 256 -c`, extract it under `~/.local/lib`, and link node, npm and npx into a folder on PATH.
- Without Node, the SkillDB plugin only searches and previews (full content needs a paid key; the operator is not identified). Not recommended.

**Recommended skills**
- `/orchestrate`: size the task and propose agents (this kit).
- `/handoff`: write a handoff note (this kit).
- `/kit-init`: a short, verified project CLAUDE.md (this kit).
- `/toggle`: turn single skills, plugins and connectors on or off by name, find what was not used for 30 days, undo. A connector is only hidden from Claude on this computer; the account is disconnected in the app alone ([docs](https://code.claude.com/docs/en/mcp#how-connectors-reach-claude-code)).
- `/hf-models`: find, compare (up to 5: params, license, gated, downloads, updated) and load Hugging Face models, plus datasets and Spaces when needed; uses a Hugging Face connector or plugin first, else extracts only the needed fields from the public API. Depth follows the level: L1 recommendation (license and size checked), L2 pipeline integration (test with a fake model), L3 commercial or production (design approved before any download). Never asks for HF_TOKEN in chat; states the download size and waits for OK before downloading weights (this kit).
- plugin-dev (Anthropic): validates plugins, agents and skills.
- code-review and Claude Security (Anthropic): review and security.
- commit-commands (Anthropic): commit and PR commands.

Install the Anthropic plugins from the app's plugin directory or `/plugin`. Connectors are in [07](07-mcp.md).

**Per-task tools** The `/document` and `/coding` commands moved to https://github.com/nkangmin/claude-code-usage-line-mode (plugin `usage-line-mode`, installed with `claude plugin install usage-line-mode@claude-code-usage-line-mode`). Plugins synced from claude.ai can only be switched in the app window or claude.ai settings. `claude plugin details <name>` shows a plugin's always-on token cost.

**Limits** Copies drift apart when only one side is edited. Skills are instructions and enforce nothing.
