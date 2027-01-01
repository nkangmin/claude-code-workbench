# 05. Sessions: resume, fork and hand off

**What** Pick work back up without retelling it, try an alternative without losing the original, and pass a task to a fresh session through a short file.

**Why** A long session is slower and more expensive, and its oldest parts are used worst ([20](20-evidence.md)). A fresh session with a good handoff often does better than the same session after many turns.

**How** ([sessions](https://code.claude.com/docs/en/sessions))
| Need | Command |
|---|---|
| Continue the last session in this folder | `claude --continue` (`-c`) |
| Pick from a list, or by name or id | `claude --resume`, `claude --resume auth-refactor`; `/resume` inside a session |
| Name a session so you can find it | `claude -n auth-refactor`; `/rename auth-refactor` |
| Try another approach, keep the original | `claude --continue --fork-session`; `/branch try-streaming` inside a session |
| Return to the session behind a pull request | `claude --from-pr 123` |

- `claude -p` runs do not show up in the picker or in `--continue`.
- Transcripts are kept as `~/.claude/projects/<project>/<session-id>.jsonl` for 30 days by default (`cleanupPeriodDays`). The token report, guard replay and eval miner here read them ([10](10-token-saving.md), [13](13-install.md)).

**Hand off through a file** When a session gets long or the topic changes, ask for a handoff note and start fresh:
```text
Write SESSION_NOTES.md: the request and constraints, decisions made, files changed,
how it was verified, what was not verified, and the next steps in order.
```
Then, in a new session: `Read SESSION_NOTES.md and continue with the next step.` This repository is maintained that way ([SESSION_NOTES.md](../maintainers/SESSION_NOTES.md)). The `/handoff` skill in [templates/basic](../../templates/basic) does the same. The installer's compact hook re-injects the end of `SESSION_NOTES.md`, `PLAN.md` or `PROGRESS.md` after compaction, so the same file also survives inside one session ([09](09-memory.md)).

Writing over `SESSION_NOTES.md` with the edit tools keeps the version before in `.claude/session-notes/`, by date. Find it with `python3 setup/hooks/workbench_notes.py search WORD`.

**What makes a good note** Decisions with their reasons, not a transcript. Exact commands and results for what was checked. An explicit "not verified" list. Next steps a stranger could start on. No secrets: it is committed.

**Limits** A note is only as good as what the session knew; a wrong conclusion gets handed on too. Keep notes short and delete them when the work is done.
