# PLAN v4.0: true workbench engine (승인됨 2026-12-22; 결정 3-6 은 기본안)

기준점: 푸시된 3.0.0 `c16c57c`. 작업 위치: `%USERPROFILE%\dev\claude-code-workbench` (Google Drive 밖), 브랜치 `control-upgrade`.
아래의 줄 번호는 `8194d03` 기준이며 `c16c57c` 는 CHANGELOG 만 다르다. 이전 계획(v5.2)은 git 이력에 있다.

경로 약칭: T = `templates/basic/.claude`, H = `setup/hooks`. 에이전트·스킬은 T 에서만 고치고 `sync_copies.py --apply --prune` 는 통합 담당만 실행한다.
공통: Python 3 표준 라이브러리만. `workbench_guard.py`, `workbench_edit_guard.py`, 비밀 가림, Hugging Face 게이트는 약화하지 않는다. 푸시는 "푸시" 라고 할 때만. 단계마다 로컬 커밋.

## P0. 3.0.0 에서 발견한 문제 (먼저)
- **플러그인 한글 스킬 이름 충돌**: `claude plugin list` 가 `기본`·`문서`·`코딩` 이 모두 `workbench:--` 가 되어 하나만 보인다고 알린다(`데이터`·`디자인`·`리서치` 도 같은 문제). `install.py` 설치본은 해당 없음.
  - 기본안: 플러그인 복사본(`setup/skills`)에서 한글 별칭을 빼고(`sync_copies.py`), 영어 이름만 둔다. 담당: `tools/sync_copies.py`, `tests/test_sync.py`, `tests/test_plugin.py`, README.
- **검사 재발 방지** (검사 규칙은 약화하지 않음):
  - 테스트의 가짜 경로를 검사기가 허용하는 `/Users/you`, `/home/me` 로 통일한다(`test_diagnose.py`, `test_pitfalls.py`, `test_router.py`). 가짜 키는 실행 중에 조립한다(`"sk-" + ...`).
  - 새 값이 다시 들어오지 않게, 추적 파일에 `publish.RULES` 를 돌리는 테스트를 추가한다(`tests/test_publish_clean.py`).
  - 한계: `release.py` 는 전체 이력을 읽으므로 이미 공개된 옛 값 때문에 계속 멈춘다. 해결은 아래 결정 1.
  - 검증: `python -m unittest tests.test_publish_clean tests.test_diagnose tests.test_pitfalls tests.test_router`

## P1. Gateway: 탐색·카드·자동 적용·Default (담당자 1명, 항목 형식을 함께 씀)
항목 형식: `{id,name,type,marketplace,trust,login,lane,what,why,source}`, `lane` = `auto|optin|manual`.
- `T/skills/mode-pick/tool_matcher.py` `:152-153,194`: 마켓플레이스 하나 대신 `plugins/marketplaces/*` 전부(이름 불일치·링크·workbench 자신은 제외). `:145` 레지스트리는 신뢰·한글 설명·별 수를 덧붙이는 용도. 자유 입력 `--text` 추가. 새 결과는 `discovered` 키에 점수순 최대 12개와 `truncated` 수(기존 `THIN`/`IRRELEVANT` 테스트 유지).
- 웹 보강: 별도 `sweep` 객체, 7일 캐시(기존 `MB cache-get/put`, 캐시 키에 정규화한 입력 포함). `cache_put` 은 https URL·길이·제어문자를 검사. web-reader 에는 사용자 원문이 아닌 분류 이름만 보낸다.
- `T/skills/mode-default/catalog_render.py`: 카드에 신뢰·로그인 배지(`:293`, `:387`), `html.escape` 와 `svg_is_safe` 유지. `mode_backup.py render_cards` 에 `--items FILE`.
- **자동 적용 레인**: 공식 id, `./plugins/` 소스, 로그인·env·MCP 비밀이 확인되지 않은 것만, 확인 1회 후. 나머지는 선택 동의 또는 수동 안내.
- 로컬 스킬 격리 `mode_backup.py judge() :1717-1730`: "일반 보조"·"불분명" 스킬은 `skills-off/` 로. `PROTECTED`(`:64`), `synced`, SKILL.md 없는 폴더는 제외.
- Default 카드: `CONNECTOR_LOOK :2491` 에 아이콘·한글 설명 추가, 알 수 없는 커넥터 대체 표시 유지.
- 검증: `python -m unittest discover -s tests -p "test_tool_matcher.py"`, 같은 방식으로 `test_mode*.py`, `test_catalog.py`, `test_default*.py`, `test_design_lint.py`
- 합격: 마켓플레이스 2개 fixture 에서 `name@market` 이 구분됨; 악성 설명이 이스케이프·길이 제한됨; 동의 없는 항목은 설치 목록에 없음; undo 가 옮긴 스킬을 전부 복원.

## P2a. 프롬프트 다이어트
- `chief-orchestrator.md:27-32`, `orchestrate/SKILL.md:30-35`: L0-L3 절차는 `hf-models/SKILL.md` 로, 두 파일에는 트리거와 게이트만(license·`gated`·용량 확인 전 코드 금지, 동의 없는 다운로드·`trust_remote_code=True` 금지, `HF_TOKEN` 요청·저장 금지, `local_files_only=True`).
- `tests/test_sync.py:62-69` 를 의미 검사로 바꾸고(게이트를 지우거나 뒤집으면 실패해야 함), `:31` 한도를 낮춘다.
- 검증: `python -m unittest tests.test_sync`

## P2b. 훅
- `H/workbench_read_guard.py:201`: 지문 = `mtime_ns` + 크기 + 앞·뒤 4KB 해시. 읽기 실패 시 허용.
- `H/workbench_modes.py` 에 모드별 `AGENTS`, `mode_backup.AGENT_POLICY :538` 과 동일성 테스트. `workbench_session.py:139` `mode_rules` 안에, 모드가 에이전트를 끄는 경우에만 한 줄.
- `workbench_trim_tests.py`: 동작은 이미 구현됨. 조합 테스트만 추가하고 새 "allow" 응답은 넣지 않는다.
- 검증: `test_read_guard*.py`, `test_gap_trim_read.py`, `test_token_hooks.py`, `test_trim*.py`, `test_beginner.py`, 새 `test_agents_ssot.py`

## P3. 편성·소유권 (P2b 뒤)
- `H/workbench_router.py:345-359`: 모드별 팀(research 에 implementer 를 권하지 않음), 200바이트 이내. `:374` 순수 질문에는 모드 안내 없음.
- `H/workbench_math.py`: `tools/diagnose.py:60-61` 의 비용 상수를 옮기고, 역할별 상한(implementer 는 opus 불가).
- `H/workbench_nudge.py:23-27`: debugger 가 꺼진 모드에서는 general-purpose sonnet 안내, 단계 상향 문구 1개.
- 새 `H/workbench_ownership.py`(PLAN.md 파트별 파싱, glob 겹침, lockfile·manifest 짝), 가드의 trigger C 에서 지연 import. 새 `tools/plan_check.py`: 범위 줄을 출력만, 겹치면 exit 1, 파싱 불가 2, `,` `;` 경로 거부.
- 검증: `test_router.py`, `test_phase4.py`, `test_math.py`, `test_orchestrate_guard.py`, `test_edit_guard.py`(수정 없이), 새 `test_plan_check.py`, `python tools/bench_dispatch.py --runs 10` 전후 비교

## P4. 자가 조정 (P3 뒤)
- `tools/diagnose.py --tuning-plan`: 허용 목록 필드만(개수·도구 이름·파일 기본 이름). 알 수 없는 모드는 `other`. 명령 해시는 넣지 않는다(짧은 명령은 추측 가능).
- 검증: `python -m unittest tests.test_diagnose` (심은 경로·프롬프트·비밀이 출력에 없어야 함)

## P5. 통합·검증
- `install.py` 의 `HOOKS` 에 새 훅, sync, README(영·한)·CHANGELOG·플러그인 버전.
- 검증: `python -m unittest discover -s tests` / `claude plugin test mods/workbench-modebar` / `python tools/sync_copies.py --check` / `python tools/check_docs.py` / `python tools/doctor.py` / `python tools/bench_dispatch.py --runs 10` (`PYTHONUTF8=1`)
- 설치본 동기화 전 `~/.claude/backups/v40-20261222/` 백업.
- 라이브 eval 은 실행 전에 묻는다(off: `--vanilla`, on: `--vanilla --plugin-dir setup`, 나머지 옵션 동일, `--run` 없이 먼저 횟수 확인). 현재 사용자 모드를 기록하고, trim 절감은 성과로 세지 않는다.

## 파트별 담당 파일 (병렬 파트끼리 겹치지 않음)
| 파트 | 담당 | 의존 |
|---|---|---|
| P0 | `tools/sync_copies.py`, `tests/test_{plugin,publish_clean,pitfalls,router}.py`, `test_diagnose.py` 의 가짜 경로 | 없음 (P1-P2 전에 완료) |
| P1 | `T/skills/{mode-pick,mode-default,기본}/**`, `tests/test_{tool_matcher,mode_pick,catalog,modes,mode_layers,design_lint}.py`, `tests/test_default_*.py` | P0 |
| P2a | `T/agents/chief-orchestrator.md`, `T/skills/{orchestrate,hf-models}/SKILL.md`, `tests/test_sync.py` | P0 |
| P2b | `H/workbench_{modes,session,read_guard,trim_tests,context}.py` 와 P2b 테스트 | P0 |
| P3 | `H/workbench_{router,nudge,math,orchestrate_guard,ownership}.py`, `tools/plan_check.py`, P3 테스트 | P2b |
| P4 | `tools/diagnose.py`, `tests/test_diagnose.py` | P3 |
| P5 | `install.py`, `setup/{agents,skills}`(sync 만), 문서, 메타데이터, `tests/test_{install,docs,multimode_e2e}.py` | 전부 |

순서: P0 → P1·P2a·P2b 병렬 → P3 → P4 → P5.

## 지시서와 현실이 다른 점
- "등록된 마켓플레이스면 자동 설치"는 하지 않는다. 등록은 검토가 아니고 플러그인 훅은 코드를 실행한다.
- 문서 3.0KB 이하는 빠듯하다. HF 블록은 약 1KB 뿐이라 편성 규칙을 1KB 더 줄여야 한다.
- 깨끗한 L1 0바이트는 이미 충족. 라우트에 걸리는 요청은 0바이트가 될 수 없다.
- 파트별 소유권은 한 폴더에서 강제할 수 없다. 파트마다 worktree 를 쓰거나 합집합만 검사한다.
- 7일 캐시, 커넥터 대체 표시, acceptEdits/auto trim 은 이미 구현되어 있다.

## 결정해 주세요 (앞이 기본안)
1. (확정) `release.py`: 이미 공개된 옛 테스트 오탐만 (blob SHA, 규칙) 단위로 예외. 검사 규칙과 `publish.py` 는 그대로.
2. 한글 별칭: 플러그인에서 제외 / 영문자를 붙여 이름 변경(명령 이름이 바뀜).
3. 등록 마켓플레이스의 비공식 플러그인: 설치 명령만 안내 / 항목별 동의 후 설치.
4. 문서 크기: 규칙 전부 유지하고 약 3.6KB / eval 에서 손실이 없을 때만 3.0KB.
5. 웹 보강: 로컬 결과가 부족하거나 요청할 때만 / 매번.
6. `plan_check`: 저장소 전용 / orchestrate 스킬과 함께 배포.
