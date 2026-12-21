# PLAN: workbench v4.0 (branch control-upgrade) — 승인 대기

규칙: stdlib만, 안전 훅 약화 없음, push/release 없음. 에이전트·스킬은 `templates/basic/.claude`에서 고치고 `sync_copies.py --apply`. 단계마다 테스트 통과 후 로컬 커밋 1개. 이전 계획은 git 기록(2ca1ef8)에 있음.

## 감사 결과 (2026-12-21)
- 기준선: unittest 584개 통과(12 skip), `sync_copies --check` in sync, `check_docs` ok. SESSION_NOTES 오탐은 재현 안 됨.
- **doctor 버그**: 이 PC의 `~/.claude/settings.json`에 옛 `playbook_*` 훅 8개와 statusLine이 남아 있고 `workbench` 플러그인도 켜져 있음. doctor는 `workbench_*` 이름만 봐서 "PASS 한 곳"이라 함. 결과: 훅 이중 실행, Read 오차단.
- 정리 명령은 `install.py --apply`가 아닐 수 있음(플러그인과 함께 쓰면 다시 이중). Phase 0에서 임시 폴더로 검증한 명령만 안내.
- `AGENTS.md`는 옛 CLAUDE.md의 "Codex" 치환본(미추적). 삭제. 루트 `CLAUDE.md`(git 제외 파일)의 `playbook_session.py` 참조 수정.
- 모드는 지금 4개. `~/.claude/mode`가 없으면 `coding`으로 동작.

## 지시서와 실제가 다른 점 (공식 문서 확인)
1. Desktop Code 탭의 `statusLine` 표시는 문서에 없음 → Phase 1 첫 작업으로 화면에서 확인. 안 보이면 statusline은 터미널용, 하단 바는 dock.
2. 플러그인은 statusLine을 못 실음 → `install.py --statusline` 별도 옵션(훅은 설치하지 않음). 기존 사용자 statusLine은 알리고 백업 후에만 교체.
3. 실행 중인 Desktop 세션에 외부에서 입력을 보내는 공식 방법 없음. 훅도 도구 호출을 강제 못 하고 지시문만 넣음.
4. `AskUserQuestion`: 호출당 질문 4개, 질문당 선택지 4개. 1단계 8개 분류 = 질문 2개 + "최근 조합/새로 고르기" 질문 1개. 2단계는 분류당 질문 2개, 호출당 분류 2개(3개 이상이면 호출 추가).
5. 플러그인·스킬·에이전트 변경은 `/reload-plugins`로 반영. Desktop에서 플러그인 MCP 연결 변화는 다음 세션부터.

## 결정 (확정)
- 별도 PC 창(dock)은 만들지 않는다. 사용은 전부 Claude 앱 안에서.
- Tier 2(비공식)는 출처를 보여주고 항목별로 체크한 것만 설치.
- mode 파일이 없으면 default. L3 규칙과 guard는 유지하고 stop·orchestrate B/C만 끔.

## 단계 (파일 / 완료 기준)
0. 위생 (완료, faab2bc).
1. 상태줄: `workbench_statusline.py`와 `install.py --statusline`. Desktop Code 탭 표시는 새 세션에서 `workbench-state/statusline-seen`으로 확인.
2. 5모드 SSOT: `default` 추가를 modes, mode_backup, catalog, session, router, stop, read_guard, orchestrate_guard, doctor, install에 반영. `/기본`·`/코딩`·`/문서`·`/데이터`·`/리서치`(+`/mode-default`), `reset-to-default`(로컬 스킬 유지, 되돌리기 가능).
3. `/mode-pick` + `taxonomy.json`(32분류 × 5~8 하위, EN/KO). 코딩은 언어를 묻지 않고 저장소 manifest 확인 후 자동 선택.
4. `tool_matcher.py` + `trusted_registry.json`(Tier 1/2/3, 7일 캐시), 원자적 교체, 비밀값 없는 인증 사전 점검, `/mode-undo`.
5. 토큰·관측: orchestrator/SKILL 중복 제거(HF 안전문 유지), 일반 L0/L1은 0바이트, diagnose 지표.
6. 최종: 전체 테스트, sync --check, check_docs, bench_dispatch --runs 10, doctor, 문서(EN/KO), 5키 보고.

## Owned files
- `install.py`, `PLAN.md`, `README.md`, `README.ko.md`, `CHANGELOG.md`, `CLAUDE.md`, `AGENTS.md`
- `setup/`: hooks/*.py, hooks/hooks.json, CLAUDE.en.md, CLAUDE.ko.md, agents/*.md, skills/**, .claude-plugin/plugin.json
- `templates/basic/.claude/`: agents/*.md, skills/**
- `tools/`: doctor.py, diagnose.py, check_docs.py, sync_copies.py, bench_dispatch.py
- `tests/*.py`
- `docs/en/*.md`, `docs/ko/*.md`

## 위험
- 전체 테스트 약 5분. 중간엔 대상 테스트만.
- Phase 2·4는 사용자 설정을 옮김: 모든 변경은 백업 먼저, 테스트는 임시 `--claude-dir`에서.

## Phase 1 결과

- 실행 중인 Desktop Code 세션에서 시험용 statusLine을 설정했으나 호출되지 않았음(약 20초 관찰, 새 세션은 미확인). 새 세션 확인법: 설치 후 `~/.claude/workbench-state/statusline-seen` 갱신 여부.

---

# v4.1: real 4-layer hot-swap, 8-step pipeline (awaiting approval)

## Checked in code and on this PC (2026-12-21)
- Plugins: `mode_backup.py` already enables, disables and installs through `claude plugin` (user scope only, official marketplaces only). Nothing changed here because the only user-scope plugin is the protected workbench one, and the three claude.ai `@synced` plugins are pushed to manual steps.
- MCP: no mutation code at all. No user-scope MCP server is configured. claude.ai connectors have no file or CLI switch.
- External skills: no mutation code. Local skills and agents: moved, with undo.
- Each mode already has 8 categories. `claude auth status` gives `loginExpiresAt` (now 2026-12-30), no token needed.

## Work, in order (tests first use a temporary config folder, never the real one)
1. `mode_backup.py`: MCP layer (`claude mcp add-json` / `remove --scope user`) and external-skill layer (copy from the local marketplace, park on switch); both in backup, undo and Default.
2. `mode_backup.py`: `@synced` plugins through `enabledPlugins` (first confirm the CLI honours it); `verify` command printing Before -> After for 4 layers.
3. `trusted_registry.json` + `tool_matcher.py`: MCP and external-skill entries per category, all 4 classes reported (`없음` when empty), description / fit / login per item.
4. `PICK.md`: the 8 steps, language confirmation (manifest detect in coding), login step, automatic SESSION_NOTES.md, new-session banner.
5. `auth_check.py`: expired or within 7 days -> ask -> `claude auth login` in the user's terminal; the user signs in.
6. Modebar labels `Default Coding Document Data Research` (mod, status line, tests, docs); install copy updated after backup.
7. All gates from the directive, headless mod load, local commit. No push.

## Defaults used unless you say otherwise
- A. `@synced` plugins: swapped too, restored by undo.
- B. MCP servers: fixed list of vendors' official servers in the registry; anything found on the web is shown with its source and added only if checked.
- C. `Default` never turns off `workbench` (its safety hooks) or the modebar.

## Limits and risks
- MCP removal keeps a copy of its config, including any API key in `env`, in `mode-backup.json` on this PC so undo can restore it.
- claude.ai connectors stay manual (shown with the exact click path).
- Login: the command can be started, but the browser sign-in is done by you.
