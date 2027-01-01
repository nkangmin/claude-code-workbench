# 10. Saving tokens and managing limits

## Global settings (all sessions)

**Find the cause first** ([token_report.py](../../tools/token_report.py)). On the machine measured, most input tokens came from a few very long conversations: 56% of all input was the part of each call above 200k tokens.

```bash
python3 tools/token_report.py
```
It prints daily calls, input and output tokens from `~/.claude/projects/`, with cache writes and reads shown apart. New tool output is written to the cache at a higher price than a cache read, so cutting output saves more cost than tokens: [caveman](https://github.com/JuliusBrussee/caveman) reports 16.3% less input but 42.9% lower cost from 57.2% fewer cache writes (its own run, 32 tasks).

`python3 tools/diagnose.py` adds a "Quantitative efficiency" section (reread tax, cache hit ratio, cost index, signal to noise, replies per session, duplicate reads). Lines marked "estimate" come from the models in [workbench_math.py](../../setup/hooks/workbench_math.py), not from measurement.

**Measured** (CLI, one machine, startup size only)
- First request: about 34,200 → 15,500 tokens. Repeated measurements vary by a few thousand.
- `/context` right after start: 23.8k → 11.4k. Compaction window: 1M → 150k.

**Estimate, not measured:** replaying past logs with a 200k window gave about 70% fewer input tokens. It leaves out the cost of compaction itself, and usage limits do not fall in the same proportion.

**Long sessions** (2026-12-05, one machine, main-session logs)
- Every turn rereads the whole context. In this kit's own long session, 40.5% of context since the last compaction was the assistant's own Bash command text (long heredoc edits) and 21.5% their output.
- Across 156 past main sessions, Bash/Write/Edit inputs over 2,000 characters were 17.0% of all logged characters, and the part of each call's input above 100k tokens was 64.1% of all input tokens.
- The context note hook ([13](13-install.md)): above 100k context tokens, and again at every 50k more, it adds one line before Claude reads the prompt with the size, a reminder that every turn rereads it, and a suggestion to run `/handoff` then `/clear` if the prompt starts a different task, otherwise to give bulky writes to a subagent and keep command output short. Silent below 100k apart from one early warning from 40k when failed and long output dominates; levels reset after `/clear` or compaction. The note also estimates replies between resets ([13](13-install.md)); that figure is a model, not a measurement.
- Replayed on the same logs it would have spoken on 89 of 606 prompts (14.7%); 17 sessions reached 100k. A resumed headless session with the threshold lowered to 1000 received "Context is about 31k tokens...".
- One rule line matches it: edit with the shortest unique anchor, give long writes (docs, many files) to a subagent, cap command output, and suggest `/handoff` then `/clear` when an unrelated task starts.

**Large tool output** (2026-12-05, one machine, [output_replay.py](../../tools/output_replay.py) on main-session logs; subagent logs left out)
- Where it goes: Bash 44.5%, MCP 30.6% (mostly browser tools), Read 15.1%, WebSearch 4.0% of tool-result characters.
- Claude Code already saves a Bash output to a file and shows a 2 KB preview once it passes a limit (tested: 11.9 KB came inline, 15.4 KB as a preview; `BASH_MAX_OUTPUT_LENGTH`, documented, lowers it: at 6000, 6.4 KB came as a preview). So the kit does not wrap every Bash command, only plain test and build commands (below) and unbounded git and container logs ([13](13-install.md)); `--lean` sets `bashOutputMaxChars: 15000`.
- The leak is reading such files, or any large file, back whole. The read guard hook stops a Read over 20 KB without offset or limit and asks for a search and a range. Logs, lock files, minified or generated files and files under `node_modules`, `dist`, `build` or `.next` are stopped from 8 KB. Over 1 MB it says never to read the file whole, or to have a subagent search it. Non-source files over 12 KB that are mostly unbroken runs of 200 or more characters (one-line base64, hex dump, minified bundle) are refused too. Passing limit reads on purpose. Grep content output without `head_limit` is capped at 100 lines. Claude Code already stops Glob at 100 paths, so the guard refuses only a match-all Glob (`**/*` and the like) in a folder holding `node_modules`, build output or a virtual environment. Replay estimate (when there was only the 20 KB limit): 7.3% of tool-result characters (approximate: the hook counts file bytes, the replay counts result characters). In a small test (a 95 KB log, find one error line, haiku, user settings off) it used 150k and 194k tokens with the guard and 191k and 262k without; every run found the line. n=2 each.
- A trim hook shortens test, build, lint and type-check output (npm, pnpm, yarn, vitest, jest, pytest, unittest, mypy, ruff, tsc, eslint, go, cargo, dotnet, msbuild, maven, gradle and more; also long `git log`, `git diff`, `git show`, `docker logs` and `docker compose logs`). Success keeps the last few lines; failure keeps the key error lines and the tail; both give the path of the full log. When it applies: [13](13-install.md).
- Web pages: the `web-reader` agent (sonnet; haiku came back empty in web collection, [12](12-model-selection.md)) returns an answer of at most 10 lines with sources. Here it would save only 2.4%, because this desktop app already reads pages in a separate agent; in a CLI session where WebFetch runs in the main context, the same replay counted WebFetch at 23% of all tool output including subagents.

| Setting (added by [`--lean`](13-install.md)) | What you give up |
|---|---|
| `autoCompactWindow: 150000` | Older details are summarized sooner |
| `disableBundledSkills` | `/code-review`, `/simplify`, `/loop`, `/schedule` and other bundled skills |
| `syncClaudeAiSkills`, `syncClaudeAiPlugins: false` | Skills and plugins synced from claude.ai (back up `~/.claude/skills/synced` first; the folder is removed) |
| `disableWorkflows`, `enableArtifact: false` | Workflows and Artifacts |
| `includeGitInstructions: false` | Built-in commit and PR guidance |
| `awaySummaryEnabled`, `autoDreamEnabled: false` | Session recap and background memory consolidation (`autoDreamEnabled` is not in the settings docs; it may do nothing) |
| `outputStyle: "Concise"` | Long explanations unless asked |
| `bashOutputMaxChars`, `MAX_MCP_OUTPUT_TOKENS`, `CLAUDE_CODE_FILE_READ_MAX_OUTPUT_TOKENS` | Large outputs arrive in parts |
| `CLAUDE_CODE_SUBAGENT_MODEL: haiku` | Possibly lower quality for subagents with no model of their own |

A per-model `modelSettings.<model>.autoCompactWindow` (the desktop app may write `"auto"`, about 400K for 1M-context models) overrides the top-level value; `python3 install.py --check` lists them.

The measurements above came from these settings applied by hand; the installer was not re-measured for tokens.

Prompt suggestions can also be turned off in the desktop app settings.

**Considered and not applied**
- Lower global effort or a Haiku default model: it can also change unattended project runs.
- Command-rewriting proxies such as rtk: they may clash with project guard hooks and allow lists.
- Turning off claude.ai connectors: almost no startup saving (5 tokens measured) and the connectors are lost.
- Turning off auto memory: stored project notes stop being read.
- Copying [claude-token-efficient](https://github.com/drona23/claude-token-efficient) whole: its own benchmark shows 4-12% less output, so only the relevant ideas went into `CLAUDE.md`.
- [ccusage](https://github.com/ryoppippi/ccusage): it measures rather than saves, and needs Node. `token_report.py` was used instead.
- Tool-output compressors such as [headroom](https://github.com/headroomlabs-ai/headroom): a proxy or extra runtime to trust; built-in output caps are used instead.
- Memory and code-graph tools ([claude-mem](https://github.com/thedotmack/claude-mem), [codegraph](https://github.com/colbymchenry/codegraph), [graphify](https://github.com/Graphify-Labs/graphify)): they need Node, a daemon or native binaries. codegraph's own run shows 62% fewer tokens per answer but about 80% more retrieval context left in the window, so judge such tools by `/context` after several turns.
- [context7](https://github.com/upstash/context7) and [claude-code-router](https://github.com/musistudio/claude-code-router): an external service with a key, or a local proxy holding API keys. The "do not guess APIs" rule covers the first need.
- A Stop hook that blocks ending a turn until checks ran ([gstack](https://github.com/garrytan/gstack) reports 42 of 66 sessions ran reviewers only after its hook stepped in): judging "was it checked" from a transcript is easy to get wrong, so the installer's version is milder and opt-in (`--stop-gate`, [13](13-install.md)).
- Code intelligence (LSP) plugins: they need a separate language server; the effect was not checked.

**Habits**
- New topic, new session (`/clear`); use `/compact` in long ones.
- Compact after research, a milestone or a dead end, not in the middle of a change.
- Give `/compact` a focus (`/compact keep the auth change, drop the test debugging`) rather than waiting for auto-compaction.
- After a failed attempt, `/rewind` (Esc twice) to before it and re-prompt with what you learned, instead of piling corrections on top.
- Ask whether you need a tool output again or only its conclusion; for the latter, a subagent keeps the reads out of your context.
- Name the files and the result you want; plan large tasks first.
- Keep screen-control tasks short; check `/context` and `/usage` now and then.
- For simple work, pick a lighter model and lower effort, and leave fast mode off. Team layout by task size: [12](12-model-selection.md).
- Use subagents and parallel sessions only when needed.
- Turn off connectors you are not using in that session. Check MCP tool definitions in `/context`; [task-master](https://github.com/eyaltoledano/claude-task-master) reports about 21,000 tokens for all 36 of its tools against about 5,000 for its 7 core ones. Deferred tool loading may make this small now (5 tokens measured for connectors above).

**Cache** ([prompt caching](https://code.claude.com/docs/en/prompt-caching))
- Pick model and effort at the start. Switching model (or using a skill or agent with another `model`) re-reads the whole history with no cache hits; effort changes do too on older models.
- The cache survives a gap of five minutes or one hour depending on account and settings (`promptCacheTtl`); a long pause in a long session re-pays the history.
- `/usage` shows cache misses and the behaviours behind 10% or more of recent usage.
- When the same command keeps failing, stop and change approach rather than retrying; [token-optimizer](https://github.com/alexgreensh/token-optimizer) does this with a hook that nudges after repeated failures; the installer adds a similar one (when the same command fails twice, or Bash fails three times in a row; [13](13-install.md)).

**Outside measurements** (checked 2026-12-07 through search or page summaries, not reproduced here)
- A [study of context files](https://arxiv.org/abs/2602.11988) reports over 20% more cost, mostly without better success: keep `CLAUDE.md` short.
- JetBrains measured [rtk](https://blog.jetbrains.com/ai/2026/07/rtk-claude-code-token-savings/) at +7.6% cost on low effort and no change on high.
- [Observation masking](https://arxiv.org/pdf/2508.21433) cut cost 52.7%, but a [later paper](https://arxiv.org/html/2611.22238) found it costs more when cached input is cheap. Not applied.

**Undo**
1. Before merging, copy `~/.claude/settings.json`, `CLAUDE.md`, `skills/synced` and `plugins/synced` to a backup folder.
2. Restore `settings.json` and `CLAUDE.md` from the copies. This also reverts any later changes to them.
3. If you used the installer, `python3 install.py --uninstall` does this instead.
4. Change the output style and prompt suggestions back in the desktop app under Settings → Claude Code.

## Multi-agent rounds

**Measured** Input tokens per round went from 38,270 to 13,721 (about 64% less). A full real round was not measured. The contribution of each item below was not measured separately either.

**How**
- Keep `CLAUDE.md` short: "details are in docs/, read them only when needed".
- Call only the agents you need ([17](17-code-first.md)) and pass only JSON between steps ([15](15-json-handoff.md)).
- Block web and MCP for agents, restrict which files they read, cap output length, retry once.
- Code does the waiting, monitoring and repeating. The model never waits or polls.
- For unattended calls, drop unneeded tool definitions with `--strict-mcp-config` and `--tools`.
- Global instructions: [CLAUDE.md](../../setup/CLAUDE.en.md) — read only the needed parts, read screens as text first, subagents sized to the task, short answers, compaction instructions.
- Global settings: [install.py](../../install.py) — output caps, default subagent model (`--lean`), a hook that trims test output.

**Managing usage limits** ([usage_gate.py](../../templates/agent-pipeline/scripts/usage_gate.py))
- Read utilization and reset time from `rate_limit_event` in `--output-format stream-json --verbose`.
- At the threshold (0.97 in the original), start no new work and wrap up.
- The original checked with `claude -p /usage` before each round (uses no model tokens).

**Limits** The event format may not be a documented contract; if it changes, reading fails silently. The original carries on when it cannot read it (fail-open).
