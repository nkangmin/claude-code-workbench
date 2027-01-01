---
name: handoff
description: Write SESSION_NOTES.md so a fresh session can continue this work
disable-model-invocation: true
---
Overwrite SESSION_NOTES.md in the project root with the Write tool (never append; the version before is kept in `.claude/session-notes/`), under 40 lines, with only these keys, short and factual, no prose:
STATUS: DONE | DONE_WITH_CONCERNS | NEEDS_CONTEXT | BLOCKED
OWNED_FILES: files changed (paths only)
FACTS/DIFF_SUMMARY: request and constraints (the user's words where possible); decisions, each with its reason
TEST_RESULT: exact commands and results
OPEN_RISKS/NEXT: not verified, open risks, then next steps in order, clear to someone who did not see this session
No secrets, raw tool output or code. If PLAN.md exists, point to it instead of repeating it.
Then tell the user, in their language: type `/clear`, then "Read SESSION_NOTES.md and continue with the next step."
