# PLAN v5.2: Default = fresh install (approved 2026-12-22)

Default (`/mode-default`, `/기본`) goes back to a freshly installed Claude Code. Everything is moved or switched off, never permanently deleted, and switching to another mode brings it back.

| Item | On Default | On the next other mode |
|---|---|---|
| `~/.claude/skills/*` except the mode skills (mode-default, 기본, mode-pick, mode-reset, coding, 코딩, document, 문서, data, 데이터, research, 리서치, design, 디자인), dot folders and `synced` | move to `skills-off/` | move back |
| `~/.claude/agents/*.md` | move to `agents-off/` | move back |
| `~/.claude/commands/*.md` | move to `commands-off/` | move back |
| `~/.claude/CLAUDE.md` | rename to `CLAUDE.md.off` | rename back |
| `statusLine`, `autoCompactWindow` in `settings.json` | remove, record the values | restore |
| User-installed plugins | disable, record the ids | enable again, unless the mode turns them off |
| MCP servers a mode added | remove (existing behaviour) | added again when picked |
| User-scope MCP servers the user added | stay on; reported as manual in the dry run and `verify` (their configs can hold secrets, so no copy is made) | nothing to do |

Kept: mode bar, mode skills, `workbench` plugin (safety hooks), `@builtin`, login, permissions, theme, `env`, marketplaces. claude.ai connectors and `@synced` entries are account settings: report them as manual.

Rules: never overwrite an existing file on move or restore (report a conflict, keep the record); a failed step keeps its record and `verify` fails; `--dry-run` lists every item; running Default twice must not lose the first record; a settings value the user set after Default is not overwritten on restore.

Implementation only changes the repo and the installed skills. The user presses Default to apply it.

Gates: `python -m unittest discover -s tests`, modebar tests, `sync_copies --check`, `check_docs`, `doctor` 0 FAIL/WARN. Local commit only, no push.
