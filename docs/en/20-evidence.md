# 20. What the setup is based on

Read in November 2026. "Abstract only" means numbers and limits come from the abstract; the paper body was not read. Long documentation pages were read partly in full and partly through summaries.

## Research
| Source | Read | Finding | Used for | Limit |
|---|---|---|---|---|
| [Evaluating AGENTS.md](https://arxiv.org/abs/2602.11988) | Abstract only | Context files did not generally improve task success and raised inference cost by over 20% on average; useful for non-standard practices | Keep rules few; no repository overviews | Measured repository files, not user-wide rules |
| [How Many Instructions Can LLMs Follow at Once?](https://arxiv.org/abs/2507.11538) | Abstract only | Best models reached 68% accuracy at 500 instructions; bias toward earlier ones | Few rules, important ones first | Keyword task, not coding |
| [Lost in the Middle](https://arxiv.org/abs/2307.03172) | Abstract only | Information in the middle of long input is used worse | Smaller working context | QA tasks, older models |
| [The Complexity Trap](https://arxiv.org/abs/2508.21433) | Abstract only | Masking old tool output halved cost and matched LLM summarization | Compact instructions drop raw output | Claude Code has no setting used here that does masking itself |
| [Context Rot](https://www.trychroma.com/research/context-rot) | Most of the report | Accuracy degrades as input grows, in all 18 models tested | Earlier compaction, `/clear` | Synthetic or narrow tasks; vendor report |

## Anthropic documentation and posts
| Source | Used for |
|---|---|
| [Best practices](https://code.claude.com/docs/en/best-practices) | Verify with evidence; put enforcement in hooks, not prose |
| [Memory](https://code.claude.com/docs/en/memory) | Short `CLAUDE.md`; file locations, imports, under 200 lines ([02](02-writing-claude-md.md)) |
| [Hooks](https://code.claude.com/docs/en/hooks) | Hook input and output format |
| [Permissions](https://code.claude.com/docs/en/permissions) | Deny rule syntax and its gaps |
| [Costs](https://code.claude.com/docs/en/costs) | Test output filter, habits |
| [Sandboxing](https://code.claude.com/docs/en/sandboxing) | Why it is mentioned but not enabled |
| [Effective context engineering](https://www.anthropic.com/engineering/effective-context-engineering-for-ai-agents) | Minimal, high-signal context (an essay, not an experiment) |
| [Subagents](https://code.claude.com/docs/en/sub-agents) | Nesting up to three layers, frontmatter fields, `CLAUDE_CODE_SUBAGENT_MODEL_FORCE` ([14](14-agent-organization.md), [12](12-model-selection.md)) |
| [Skills](https://code.claude.com/docs/en/skills) | Commands moved to `.claude/skills/`, `disable-model-invocation` ([08](08-skills.md)) |
| [Headless](https://code.claude.com/docs/en/headless) | `--json-schema` / `structured_output`, `--bare`, turn and budget caps ([15](15-json-handoff.md), [19](19-unattended-runs.md)) |
| [Prompt caching](https://code.claude.com/docs/en/prompt-caching) | Model and effort switches, TTL, `/usage` ([10](10-token-saving.md)) |
| [Common workflows](https://code.claude.com/docs/en/common-workflows) | Plan mode, `--worktree` and `.worktreeinclude` ([01](01-daily-workflow.md), [06](06-parallel-work.md)); read December 2026 |
| [Checkpointing](https://code.claude.com/docs/en/checkpointing) | What `/rewind` restores and what it does not ([01](01-daily-workflow.md)); read December 2026 |
| [MCP](https://code.claude.com/docs/en/mcp) | `claude mcp add`, scopes, `${VAR}` in `.mcp.json`, output limits, tool search ([07](07-mcp.md)); partly read, December 2026 |
| [Permission modes](https://code.claude.com/docs/en/permission-modes) | Mode table, deny rules in every mode, auto-mode pauses ([04](04-permissions-sandbox.md)); partly read, December 2026 |
| [Sandboxing](https://code.claude.com/docs/en/sandboxing) (again) | What the sandbox covers and does not, platforms ([04](04-permissions-sandbox.md)); partly read, December 2026 |
| [Sessions](https://code.claude.com/docs/en/sessions) | Resume, fork, names, transcript retention ([05](05-sessions-handoff.md)); read December 2026 |
| [Scheduled tasks](https://code.claude.com/docs/en/scheduled-tasks) | `/loop`, 30-day expiry, durable options ([19](19-unattended-runs.md)); read December 2026 |
| Best practices (again) | Who-decides table, "Instead of / Try" prompts, `Stop` hook example, habits to drop ([01](01-daily-workflow.md), [03](03-review-and-verification.md)); December 2026 |
| [Model configuration](https://code.claude.com/docs/en/model-config), [Costs](https://code.claude.com/docs/en/costs) | Aliases including `opusplan`; Sonnet for most coding, Opus for architecture; agent teams about 7× tokens in plan mode ([12](12-model-selection.md)); partly read, December 2026 |
| [Plugins reference](https://code.claude.com/docs/en/plugins-reference), [Plugin marketplaces](https://code.claude.com/docs/en/plugin-marketplaces) | `plugin.json`, `hooks/hooks.json`, `${CLAUDE_PLUGIN_ROOT}`, marketplace from a subfolder ([13](13-install.md)); December 2026 |
| [Harness design for long-running apps](https://www.anthropic.com/research/harness-design-long-running-apps) | A separate skeptical evaluator ([16](16-code-veto.md)) |
| [Effective harnesses for long-running agents](https://www.anthropic.com/research/effective-harnesses-for-long-running-agents) | Progress file and git between sessions ([19](19-unattended-runs.md)) |
| [Multi-agent research system](https://www.anthropic.com/research/multi-agent-research-system) | 90.2% better at about 15× tokens ([14](14-agent-organization.md)) |
| [Honeytokens](https://www.anthropic.com/research/honeytokens) | About 93% of escapes would have been stopped ([11](11-hook-guard.md)) |
| [Components of agent memory](https://www.anthropic.com/research/components-of-agent-memory) | Say what memory is for, not how to use it ([09](09-memory.md)) |
| [Demystifying evals](https://www.anthropic.com/research/demystifying-evals-for-ai-agents) | Start with 20-50 tasks from real failures; pass^k for consistency. [eval_mine.py](../../tools/eval_mine.py), [eval_run.py](../../tools/eval_run.py) |

Docs and posts read in December 2026. CLI flags were checked on Claude Code 2.1.332 (`--max-turns`, `--permission-prompts none`).

## Community repositories
READMEs of Claude Code and agent repositories with many stars, downloads or recommendations, read in December 2026. Their numbers are their own.

| Source | Idea | Used for |
|---|---|---|
| [andrej-karpathy-skills](https://github.com/multica-ai/andrej-karpathy-skills) | Simplicity first, surgical changes | One `CLAUDE.md` line: smallest change, leave unrelated code alone |
| [ponytail](https://github.com/DietrichGebert/ponytail) | Check the codebase and standard library before writing new code | Same line ("reuse what exists") |
| [rtk](https://github.com/rtk-ai/rtk) | Cut output, but say where the full version is | Test trim hook keeps the full log in a temp file |
| [gstack](https://github.com/garrytan/gstack) | Destructive-command guard (98.1% caught in its replay); hooks enforce what models skip | Supports the existing guard; no change |
| [claude-code-best-practice](https://github.com/shanraisshan/claude-code-best-practice) | Focused `/compact`, `/rewind` over correcting, subagents for context | Habits in [10](10-token-saving.md) |
| [ECC](https://github.com/affaan-m/ECC) | Guard covers path `git checkout` and `find -exec` | Guard asks before `checkout -- .`, `restore`, `find -exec rm` |
| [ponytail](https://github.com/DietrichGebert/ponytail) | "98% of risky logic ships with a test" vs 68% without | One `CLAUDE.md` line on small tests for risky logic |
| [gstack](https://github.com/garrytan/gstack) | Replays real commands to count false alarms (0.39% asked on harmless) | [guard_replay.py](../../tools/guard_replay.py) |
| [caveman](https://github.com/JuliusBrussee/caveman), [ccusage](https://github.com/ryoppippi/ccusage) | Cost tracks cache writes, not only tokens | Cache write/read columns in `token_report.py` |
| [task-master](https://github.com/eyaltoledano/claude-task-master) | MCP tool definitions cost tokens | Habit in [10](10-token-saving.md) |
| [defending-code-reference-harness](https://github.com/anthropics/defending-code-reference-harness) | Finder → critic → judge in clean contexts | Note in [14](14-agent-organization.md) |
| [ratchet](https://github.com/itsthecsguy/ratchet) | Confirmed finding → rule + test, logging before blocking | Note in [11](11-hook-guard.md) |
| [cc-safety-net](https://github.com/kenryu42/cc-safety-net) | Guard shell reads of secrets | Guard asks before `cat .env`, `~/.ssh`, `~/.aws` |
| [planning-with-files](https://github.com/OthmanAdi/planning-with-files) | Plan file re-read after compaction (13.3 → 5.0 turns, its own run) | [workbench_compact.py](../../setup/hooks/workbench_compact.py) |
| [context-mode](https://github.com/mksglu/context-mode) | Tools return the answer, not raw data | Note in [17](17-code-first.md) |
| [token-optimizer](https://github.com/alexgreensh/token-optimizer) | Nudge after repeated failures | [workbench_nudge.py](../../setup/hooks/workbench_nudge.py) |
| [agnix](https://github.com/agent-sh/agnix) | Lint agent config files | Mentioned in [08](08-skills.md); not installed (extra runtime) |
| [backpass](https://github.com/kunchenguid/backpass), [claude-reflect](https://github.com/BayramAnnakov/claude-reflect) | Change memory only with evidence | One line in [09](09-memory.md) |
| [taskmaster](https://github.com/blader/taskmaster) | Stop gate on a fixed done token | Opt-in [workbench_stop.py](../../setup/hooks/workbench_stop.py), checking for a command after the last code edit instead of a token |
| [superpowers](https://github.com/obra/superpowers), [learn-claude-code](https://github.com/shareAI-lab/learn-claude-code), [security-audit-skill](https://github.com/cloudflare/security-audit-skill), [autoresearch](https://github.com/karpathy/autoresearch) | Re-inject rules after compaction; Stop gates; a separate refuter; keep-or-discard loops | Rules not re-injected: the [memory docs](https://code.claude.com/docs/en/memory) say `CLAUDE.md` is re-read after `/compact`. Stop gate opt-in only (fired on 0.2% of past turns). Others not applied: unmeasured |

**Comparison with the most-starred guides (December 2026)** READMEs of superpowers, ECC, claude-code-best-practice, awesome-claude-code and claude-code-tips, and the official best practices, were read again (partly in full, partly through summaries) and compared topic by topic. Topics found in two or more of them and missing here led to [03](03-review-and-verification.md), [04](04-permissions-sandbox.md), [05](05-sessions-handoff.md), recurring runs in [19](19-unattended-runs.md), the plugin, [templates/basic](../../templates/basic), [evals/](../../evals) and Korean docs. Not taken: voice and phone control, multi-harness packaging (other tools), and the [plugin docs](https://code.claude.com/docs/en/plugins-reference)' optional fields beyond what `claude plugin validate` needs.

Also read, not applied: opencode, Codex, Gemini CLI, Cline, OpenHands, deer-flow, oh-my-openagent, pi, ruflo, Playwright MCP, claude-code-action, Agent SDK, agency-agents, gsd, addyosmani/agent-skills, anthropics/skills, awesome-claude-code. They are other harnesses, need extra runtimes or services, or repeat what is already here.

**How to read a saving claim** Block the tool in the comparison arm (codegraph found 26 of 28 control runs used it anyway), keep an untouched holdout (headroom keeps 10%), and give n.

None of these sources tested this setup as a whole. It is a reasonable starting point, not a proven optimum: measure on your own work.

## Dispatcher benchmark (measured 2026-12-16)
`python3 tools/bench_dispatch.py --runs 20` (N=20 per event) on macOS (Darwin), Python 3.13.17. Not measured on Windows or Linux; process start-up costs differ there, so do not read these as Windows numbers.

| Event | Dispatcher median / p95 ms | Separate scripts median / p95 ms | Speedup |
|---|---|---|---|
| pre-bash | 156.4 / 216.5 | 225.0 / 258.2 (2 processes) | 1.44x |
| pre-edit | 107.0 / 118.2 | 163.2 / 186.7 (2 processes) | 1.53x |
| user-prompt | 160.1 / 198.4 | 358.5 / 444.1 (3 processes) | 2.24x |
| session-start | 112.5 / 128.2 | 105.1 / 125.4 (1 process) | 0.93x |

Method: the hooks of one event run as sequential per-script processes versus one dispatcher process, with synthetic payloads. session-start compares one script, so there is no speedup (the difference is noise). One machine, one run; treat it as a rough indication.
