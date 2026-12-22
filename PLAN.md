# PLAN: workbench v5.1 (branch control-upgrade) — 승인 대기

범위: (1) Default 뒤에도 모드가 더한 항목이 남는 문제, (2) coding·document·data·research 추천을 Design 수준으로. 그 밖의 기능은 넣지 않음. 이전 계획(v5.0)은 git 기록에 있음.
규칙: stdlib만, 안전 훅 약화 없음, push 없음. `templates/basic/.claude`에서 고치고 `sync_copies.py --apply --prune`.

## 조사 결과 (2026-12-22, 읽기 전용, CLI 2.1.346)
| 대상 | 디스크 상태 | 판정 |
|---|---|---|
| figma, frontend-design | `installed_plugins.json`에 user 설치로 남음(00:57 설치), `settings.json`은 false | **원인.** Default는 `disable`만 함. verify도 켜짐 여부만 봐서 성공으로 보고 |
| playwright MCP | `~/.claude.json` 최상위·프로젝트 모두 없음, `claude mcp list`에 없음 | 제거됨 |
| playground 스킬 | `skills/`에 없고 `skills-off/`에 있음 | 제거됨 |
| Desktop MCP 설정 | `%APPDATA%\Claude\claude_desktop_config.json` 없음 | 해당 없음 |
| 열려 있는 세션 | Default 뒤에도 playground·figma 스킬과 playwright 도구가 이 세션 목록에 남아 있음 | 새 세션에서 사라지는지 적용 뒤 확인 필요 |

## 1. Default 수정 (`mode-default/mode_backup.py`)
- 모드가 `install`을 실행한 플러그인만 `managed.json`에 `installedByMode: true`로 기록.
- Default(`reset-to-default`)는 그 항목만 `claude plugin uninstall <id> --scope user`. 성공하면 기록 삭제, 실패하면 기록 유지하고 `failed`.
- **지시서와 다른 점:** `enabledBefore: false`는 삭제 근거로 쓰지 않음. 사용자가 미리 설치해 두고 꺼 둔 플러그인도 이 값이라 지워질 수 있음.
- 제외: `@builtin`, `@inline`, `workbench`, `@synced`, 모드 전에 설치된 것.
- undo: 삭제한 항목은 `install`로 되돌림. `--keep-data`로 플러그인 데이터는 보존.
- verify: 삭제 대상이 `plugin list`에 남아 있거나, 모드가 더한 MCP가 `mcp list`·`.claude.json`에, 외부 스킬이 `skills/`에 있으면 `ok: false`.
- 이 PC의 기존 2개(figma, frontend-design)는 표시가 없음. 설치 시각이 Design 적용과 같으므로, 백업 뒤 **한 번만 직접 uninstall**.

## 2. 추천 보강 (`mode-pick/trusted_registry.json`, `tool_matcher.py`, `test_tool_matcher.py`, `test_mode_pick.py`)
- 흐름(4→5→6단계)은 다섯 모드가 이미 같은 `PICK.md`를 씀. 차이는 레지스트리 내용뿐.
- 부족한 분류(로컬 포함 합계 4 미만): mail 2, translate 2, notion 2, decide 2, edit 3, form 3, sql 3, test 4(외부 2) 등.
- 웹 항목은 web-reader(haiku)로 URL과 별 수를 실제 확인한 것만 넣음.
- **관련 있는 것이 4개가 안 되면 채우지 않고** `supplement`로 알림. 억지 항목 금지.
- 테스트는 빈 `claude-dir`로 실행해 이 PC의 로컬 스킬에 기대지 않음. 모든 분류·하위 작업이 4개 이상 또는 `supplement`, 노션 외 분류에 notion 없음.

## 3. 마무리
- `sync_copies.py --apply --prune` → `~/.claude/backups/v51-20261222/` 백업 → `~/.claude/skills/` 동기화.
- 게이트(PYTHONUTF8=1, `WORKBENCH_CLAUDE_BIN=none-such`): unittest, modebar 6/6, `sync_copies --check`, `check_docs`, doctor 0 FAIL/WARN.
- reviewer(opus) 1회(삭제 경로), CHANGELOG, `control-upgrade` 로컬 커밋, 5개 키 보고.
- 미검증으로 남을 것: 앱 화면에서 실제로 사라지는지(사용자가 새 세션에서 확인).
