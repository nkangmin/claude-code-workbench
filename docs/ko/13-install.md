# 13. 명령 하나로 사용자 전체 설정

상태 표시줄은 https://github.com/nkangmin/claude-code-usage-line-mode 로 옮겼습니다.

[install.py](../../install.py)는 `~/.claude/`에 설정을 더한다. Python 3 표준 라이브러리만 쓴다.

```bash
python3 install.py
```
무엇이 바뀌는지 보여주고 아무것도 쓰지 않는다.

```bash
python3 install.py --apply
```
안전 프로필을 설치한다. `--lang ko`는 한국어 규칙을 넣는다. `--lean`은 공격적인 토큰 절약 설정을 더한다.

```bash
python3 install.py --uninstall
```

```bash
python3 install.py --check
```
`~/.claude`가 이 저장소와 다른 곳(훅 파일, `settings.json`에 빠진 훅, 오래되었거나 고친 규칙 블록)을 보고하고, 하나라도 있으면 종료 코드 1. 아무것도 쓰지 않는다.

```bash
python3 tools/doctor.py
```
읽기 전용 상태 점검: 훅이 어디서 오는지(플러그인과 `install.py`가 겹치는지), 설치된 파일, `autoCompactWindow` 덮어쓰기, 모드 기록, 프로젝트의 `.env` 보호와 git이 추적하는 비밀로 보이는 파일 이름. 실패가 있으면 종료 코드 1. `--claude-dir`, `--project`, `--json`.

## 플러그인 (훅, 규칙, 에이전트, 스킬)
`install.py` 대신 Claude Code 플러그인으로 설치할 수 있다:
```text
/plugin install workbench --marketplace nkangmin/claude-code-workbench
```
셸에서는 `claude plugin marketplace add nkangmin/claude-code-workbench` 뒤 `claude plugin install workbench@claude-code-workbench`.

- 훅: 명령 가드, 읽기·Grep 상한, 테스트·빌드 출력 자르기, 반복 실패 넛지, 편집 가드, 편집 뒤 문법 검사, 컨텍스트 알림, 모호한 요청 확인, 압축 뒤 진행 파일 다시 넣기([hooks.json](../../setup/hooks/hooks.json)).
- 규칙: 플러그인의 `CLAUDE.md`는 불러지지 않으므로 SessionStart 훅이 공통 규칙과 현재 작업 모드의 규칙을 넣는다.
- 에이전트 8개([22](22-orchestrator.md)), 스킬 `/workbench:start`, `orchestrate`, `safe-ask`, `handoff`, `kit-init`, `hf-models`, `fix`, `check`, `idea`, `toggle`, 작업 모드 명령 `coding`, `document`, `research`, `data`, `mode-default`, `mode-reset`.
- deny 규칙과 설정은 플러그인이 더하지 못한다(`/start`가 `.env` 보호가 없거나 git이 이미 비밀 파일을 추적하면 알려 준다).
- **플러그인과 `install.py` 중 하나만 쓴다.** 둘 다 쓰면 훅이 두 번 돈다.
- Windows: 훅은 bash에서 `python3`, `python`, `py -3` 순으로 시도한다. Git Bash가 없으면 플러그인 훅이 돌지 않으니 `install.py`를 쓴다. 자르기 훅은 Bash 도구만 바꿔 쓰고 PowerShell은 바꾸지 않는다. Windows에서 직접 확인하지는 않았다.
- 끄기: `WORKBENCH_DISABLED_HOOKS=guard,read,trim,nudge,context,scope,session,compact,fastcheck,editguard,orchestrate,router,originals,mcptrim,usage,notes,brain`(필요한 것만, `all`).

## Windows
- 같은 명령을 `python3` 대신 `py`로 실행한다.
- 훅은 설치기를 실행한 Python으로 직접 시작된다. Python을 옮기거나 업그레이드하면 다시 설치한다.
- 가드는 PowerShell 도구(`Remove-Item -Recurse`, `rd /s`, `irm ... | iex`)도 본다. 테스트 출력 자르기는 Git Bash에만 적용된다.
- Git for Windows를 권한다. 나중에 설치하거나 지우면 제거 후 다시 설치한다.

## 내 파일을 다루는 방식
- 없는 키와 목록 항목만 더한다. 기존 값은 그대로 두고 보고한다.
- 쓰기 전에 `settings.json`, `CLAUDE.md`, claude.ai 동기화 폴더를 `~/.claude/backups/workbench-<time>/`에 복사한다.
- 제거는 설치기가 더한 것만 지운다(`~/.claude/workbench-manifest.json`에 기록). 나중에 바꾼 값은 남는다.
- `settings.json`이나 `CLAUDE.md`가 심볼릭 링크면 링크를 유지하고 대상 파일에 쓴다. 설치 뒤 `CLAUDE.md`를 고치지 않았으면 제거하면 원래 바이트 그대로 돌아온다. `settings.json`은 JSON을 다시 쓰므로 서식은 달라질 수 있다.
- JSON이 잘못됐거나, 같은 이름의 훅 파일이 설치기가 넣은 것이 아니면 아무것도 바꾸지 않고 멈춘다.
- 다시 실행하면 설치기가 쓴 그대로의 `CLAUDE.md` 블록은 제자리에서 갱신한다(`--lang`을 주지 않으면 언어 유지). 직접 고친 블록은 그대로 두고 `--check`가 알려 준다. 모드 분리 전의 블록(표식 없음)에는 모든 규칙이 있으므로, `--apply`를 다시 하기 전까지(수정하지 않은 규칙 블록은 제자리에서 갱신된다) 세션 훅은 모드 규칙을 넣지 않는다.

## 안전 프로필 (기본)
| 더하는 것 | 목적 | 주의할 점 |
|---|---|---|
| `CLAUDE.md`의 짧은 공통 규칙. 현재 모드의 규칙은 세션 훅이 넣는다 | 근거로 검증, 외부 글은 자료, 필요한 것만 읽기, L3 승인 게이트, 모델을 명시한 짧은 서브에이전트 지시([12](12-model-selection.md)) | 세션마다 수백 토큰 |
| `permissions.deny`: `Read(**/.env)`, `Read(~/.ssh/**)`, `Read(~/.aws/**)` | 비밀을 대화 밖에 둔다 | Claude는 파일 도구로 이 파일을 읽거나 고칠 수 없다. Bash에서는 가드가 `cat .env`, `~/.ssh`, `~/.aws` 전에 묻는다. 스스로 파일을 여는 스크립트는 막지 못한다 |
| [workbench_guard.py](../../setup/hooks/workbench_guard.py) | 재귀 삭제, 강제 푸시, `reset --hard`, `clean -f`, `find -delete` / `-exec rm`, 커밋 안 한 변경 버리기(`checkout -- .`, `restore`), 원격 브랜치 삭제, `stash drop`/`clear`, `branch -D`, 내려받아 실행(셸이나 인자 없는 `python`/`perl`/`ruby`/`node`로), `dd of=/dev/...`, `mkfs`, `shred`, `shutil.rmtree`, `rsync --delete`, `sudo`, 셸로 `.env`, `.ssh`, `.aws`, `.gnupg`, `.netrc`, Docker·`gh` 인증 파일 읽기 전에 묻는다. DB 클라이언트에 보내는 파괴적 SQL, `prisma migrate reset`, `alembic downgrade`, `terraform destroy`, `kubectl delete`, `docker system prune -a`, 배포 명령, DB 초기화, 패키지 공개, 비밀 키 파일 읽기, 환경 변수 덤프도 묻는다(파일에서 읽는 SQL과 인터프리터가 실행하는 코드는 보지 못한다). 비밀 변수 출력(`echo $API_TOKEN`. `MAX_TOKENS` 같은 토큰 수 이름은 묻지 않는다. 중첩된 `$( )`·백틱, 소문자 이름, PowerShell `[Environment]::GetEnvironmentVariable`, 따옴표 없는 heredoc, `> >(cmd)`, `/dev/fd/1`, `$env:X | Write-Output`은 잡고, `v=$TOKEN; echo $v` 같은 대입 우회, `${!name}`, `declare -p`는 못 잡는다), `.pfx`, `.p12`, `.jks`, `.kdbx`, `.envrc`, `service-account*.json` 읽기, `kubectl drain`/`cordon`, `aws`·`gsutil`의 클라우드 자원 삭제도 묻는다 | 지켜보지 않는 `claude -p`는 답할 수 없어 거부된다. 패턴은 피해 갈 수 있다. 따옴표 안 글자, heredoc 본문, `#` 주석은 무시하지만, heredoc 본문 밖에서 명령이 글자를 코드로 실행하거나(`bash`, `sh -c`, `eval`, `ssh`, `trap`, `xargs`, `-c` 등, 이름을 따옴표로 감싸도) 작은따옴표 밖에서 명령 치환(`$(`, 백틱)을 쓰면 원문 그대로 검사한다. 큰따옴표 안 `"$HOME/..."`은 실제 경로로 펼쳐지므로 검사한다. `/tmp/`, `/private/tmp/`, `/var/folders/`, `${TMPDIR:?}/` 아래만 지우는 평범한 `rm -r`은 묻지 않는다 |
| [workbench_trim_tests.py](../../setup/hooks/workbench_trim_tests.py) | 테스트·빌드·린트·타입 검사 명령(npm·pnpm·yarn, vitest, jest, pytest, unittest, mypy, ruff, tsc, eslint, next build, go, cargo, dotnet, msbuild, maven, gradle 등)의 긴 출력을 줄인다. 범위를 정하지 않은 `git log`, `git diff`(`git -C <경로> ...` 포함), `git show`, `docker logs`, `docker compose logs`, `kubectl logs`(`-f`, `--tail`, 줄 수 제한, `--stat`, `--name-only`, `--no-patch`, `-s`, `REV:file`이 있으면 제외)도, 권한 규칙이 이미 허용하는 명령이거나 모드가 `auto`·`bypassPermissions`일 때만 줄인다. 100줄이 넘으면 git은 앞 80줄, 로그는 끝 80줄을 남긴다. 테스트·빌드는 성공하면 마지막 15줄, 실패는 핵심 오류 줄과 마지막 80줄. 전체 로그는 나만 읽을 수 있는 임시 파일에 남고 경로가 출력된다. 14일이 지난 줄이기 로그는 임시 폴더에서 지운다(하루에 한 번, `workbench-*.log` 일반 파일만). 그래서 긴 git diff의 전체 로그는 최대 14일 남는다(권한 0600) | watch 모드, 백그라운드 실행, 파이프·리다이렉션·`&&` 같은 복합 명령, `--help`·목록 출력, PowerShell에는 적용하지 않는다. 바뀐 명령은 allow 규칙에 맞지 않으므로, `default`·`acceptEdits`·`dontAsk` 모드에서는 원래 명령이 이미 내 allow 규칙에 맞고(프로젝트·local 규칙은 신뢰한 폴더에서만 인정), deny·ask 규칙에 걸리지 않고, 조직 관리 정책이 감지되지 않을 때만 훅이 "allow"로 답한다. deny 규칙은 바뀐 명령에도 적용된다. 그 밖에는 확인창이 뜰 수 있다. 따옴표나 글롭 문자가 든 명령은 자동 허용하지 않고, `dontAsk`에서는 허용할 수 없는 명령을 바꾸지 않는다. 감지하는 정책은 `managed-settings.json`과 `managed-settings.d/`, macOS MDM plist, Windows 정책 레지스트리(HKLM·HKCU), 설정 폴더의 서버 관리 캐시(`remote-settings.json`)다. 아직 캐시되지 않은 서버 정책, 게이트웨이, WSL에서의 Windows 레지스트리는 감지하지 못한다. headless `claude -p`는 이렇게 허용되거나 권한 모드가 `auto`나 `bypassPermissions`일 때만 바꿔 쓴다 |
| [workbench_nudge.py](../../setup/hooks/workbench_nudge.py) (`PostToolUseFailure`) | 같은 명령이 두 번 실패하면 원인부터 찾으라고 알린다. Bash 연속 실패가 막힌 것으로 보이거나(기본값으로 3번째) 오류가 번갈아 나오면, 재시도를 멈추고 오류 끝부분과 path:line만 새 `debugger`에 넘기라고 연속 실패당 한 번 알린다 | 세션 기록에서 판단한다. 아니면 조용하다 |
| [workbench_read_guard.py](../../setup/hooks/workbench_read_guard.py) (`PreToolUse`, `Read\|Grep\|Glob`) | offset·limit 없이 20KB가 넘는 텍스트 파일 Read를 막고 검색 뒤 범위 읽기를 요구한다. 로그·lock·생성·빌드 출력 파일과 `.csv`, `.tsv`, `.ndjson`, `.har`, `.trace`는 8KB부터(data 모드는 `.sql`, `.json`도 해당하며 `data_profile.py`를 안내한다). 더 작아도 반복이 아주 심한 파일(12KB 초과, 소스 코드 제외)은 막고, 12KB가 넘고 바이트가 무작위처럼 보이는 불투명한 파일도 막는다. 소스가 아닌 12KB 초과 파일 중 대부분이 끊기지 않는 200자 이상 덩어리인 것(한 줄 base64, hex 덤프, 압축된 번들)도 막는다. 줄바꿈된 base64, xxd 출력, 공백이 많은 압축 코드는 통과한다. 한 세션에서 바뀌지 않은 같은 범위를 두 번 읽으면 한 번 거절하고, 같은 호출을 다시 하면 통과한다. `head_limit` 없는 Grep 내용 출력은 100줄. Claude Code가 이미 Glob을 경로 100개로 자르므로, 전부 맞는 패턴(`*`, `**`, `**/*`, `**/*.*`)만, 검색하는 폴더에 `node_modules`, `dist`, `build`, `.next`, `.venv`, `venv`, `target`, `__pycache__`가 있을 때 거절한다 | limit을 주면 일부러 읽을 수 있다(1MB가 넘으면 통째로 읽지 말라고 한다). 이미지, PDF, 노트북은 통과. 측정은 [10](10-token-saving.md) |
| [workbench_fast_check.py](../../setup/hooks/workbench_fast_check.py) (`PostToolUse`, `Edit\|Write\|MultiEdit`) | 방금 고친 파일의 문법 검사: Python 파싱, JSON·TOML(Python 3.11+)·XML(`.xml`, `.csproj`, `.props`, `.targets`, `.svg`) 로드, Markdown의 안 닫힌 코드 펜스. 줄과 열을 Claude에 알린다 | 읽기 전용, 통과하면 조용하다. 1MB 넘는 파일, 주석 있는 JSON, DOCTYPE·ENTITY가 있는 XML은 건너뛴다. 끄는 이름: `fastcheck` |
| [workbench_context.py](../../setup/hooks/workbench_context.py) (`UserPromptSubmit`) | 컨텍스트가 100k 토큰을 넘으면, 그리고 50k 늘 때마다 다시 알린다. 단계가 오를수록 강해진다: 100k는 작업 나누기, 150k는 서브에이전트에 맡기고 단계 끝에 `/compact`나 `/handoff`, 200k부터는 큰 일을 시작하지 말고 `/handoff` 뒤 `/clear`. 사용자에게도 한 줄을 보여 준다. 알림에는 초기화 사이 응답 수의 추정치가 붙는다. 40k~100k에서는 실패 출력과 긴 결과가 대부분이면 한 번 미리 경고한다(연속 세 번 실패하면 `/compact`가 아니라 `/handoff` 뒤 `/clear`를 권한다) | 크기는 기록에서 마지막 메인 세션 응답의 사용량(입력 + 캐시 읽기 + 캐시 생성). 100k 아래에서는 그 경고 말고는 조용하고 `/clear`나 압축 뒤에는 단계가 처음으로 돌아간다. 추정치(`workbench_math.py`)는 측정이 아니라 모델이며, 여기 쓰는 인계 비용은 `WORKBENCH_HANDOFF_COST`(기본 600000, 가정값)로 정한다. `WORKBENCH_CONTEXT_FIRST`, `WORKBENCH_CONTEXT_STEP`로 숫자를 바꾼다. 측정은 [10](10-token-saving.md) |
| [workbench_scope.py](../../setup/hooks/workbench_scope.py) (`UserPromptSubmit`) | 파일을 말하지 않은 짧고 넓은 수정 요청("다 고쳐줘", "이거 좀 손봐줘", "여기에 로그인 기능 추가해줘")이면 목표, 바꿀 파일, 위험도를 먼저 말하고 묻게 한다 | 정규식이라 놓치거나 잘못 걸릴 수 있다 |
| [workbench_session.py](../../setup/hooks/workbench_session.py) (`SessionStart`) | 시작·`/clear`·압축 때 `~/.claude/mode`의 모드 규칙을 넣는다(없으면 `default`라 넣지 않는다). 설치한 규칙이 한국어면 한국어다. 플러그인에서는 공통 규칙도 넣는다. 코치 모드가 켜져 있으면 쉬운 말 안내를 더한다. 프로젝트에 `.claude/pitfalls.md`가 있고, 프로젝트나 상위 폴더가 Claude 설정(`CLAUDE_CONFIG_DIR` 또는 홈의 `.claude.json`)에 `hasTrustDialogAccepted`로 있으면 넣는다. 프로젝트 밖으로 나가는 링크·하드링크, 상대 경로이거나 프로젝트 안인 `CLAUDE_CONFIG_DIR`은 거절하므로 새로 clone한 폴더에서는 조용하다(1,500자까지. 초안은 `python3 tools/pitfalls.py`이며 `--project DIR`(기본은 `--out`이 든 저장소) 안에서 돈 세션만 쓰고, `--all-projects`는 전부 훑는다). 14일이 지난 훅의 세션 상태 파일을 지운다(하루에 한 번까지) | 코치 모드는 `/start`가 켜고 `/start off`가 끈다(`--agents` 필요). `WORKBENCH_COACH=1`/`0`이 우선한다 |
| [workbench_compact.py](../../setup/hooks/workbench_compact.py) (`SessionStart`, `compact`) | 압축 뒤 프로젝트 루트의 `PLAN.md`, `PROGRESS.md`, `SESSION_NOTES.md` 중 처음 것을 다시 넣는다(끝 8,000자). `.claude/pitfalls.md`도 넣는다(세션 훅과 같은 신뢰 조건). 진행 파일은 프로젝트 밖으로 나가는 링크나 하드링크면 거절한다(신뢰 조건은 없다) | 이 훅은 규칙을 넣지 않는다. `CLAUDE.md`는 압축 뒤 다시 읽히고 모드 규칙은 세션 훅이 다시 넣는다. 둘 다 없으면 조용하다 |
| [workbench_edit_guard.py](../../setup/hooks/workbench_edit_guard.py) (`PreToolUse`, `Edit\|Write\|MultiEdit\|NotebookEdit`) | 수정 범위를 정하지 않으면 조용하다. `WORKBENCH_READONLY=1`은 모든 수정을 거부한다. `WORKBENCH_OWNED_FILES`(상대 경로나 글롭, 쉼표로 구분)나 `.claude/edit-scope.json`(`{"allow": [...], "deny": [...]}`, deny 우선. `CLAUDE_PROJECT_DIR`이 없으면 현재 폴더에서 `.git` 루트까지 올라가며 찾는다. deny는 대소문자를 구분하지 않고, 글롭은 일치한 것 아래 전부를 덮으며, `/`가 없는 글롭(`*.pem`)은 어느 깊이에서나 맞는다)은 수정을 그 파일로 제한하며, 둘 다 있으면 둘 다 맞아야 한다. 범위가 켜진 동안에는 프로젝트 밖 경로, 범위 파일, `.claude/settings*.json`, `.claude/hooks/**`, `.claude.json`이 잠긴다. 범위 설정이 잘못되면 모든 수정을 거부한다 | 세션 전체에 범위 하나이며, 병렬 `implementer`별 범위가 **아니다**. 셸 명령(Bash, PowerShell)은 여전히 어떤 파일이든 쓸 수 있다. 끄는 이름: `editguard` |
| [workbench_orchestrate_guard.py](../../setup/hooks/workbench_orchestrate_guard.py) (`PreToolUse`, `Edit\|Write\|MultiEdit\|NotebookEdit`) | 위험 경로(auth, login, payment, migration, schema, deploy, security 등) 수정, 또는 한 턴의 세 번째 코드 파일 수정을, 대화 기록에 `PLAN.md`·사용자 승인·`chief-orchestrator`/`architect` 실행이 없으면 없는 동안 계속 거절한다. `PLAN.md`, `PROGRESS.md`, `SESSION_NOTES.md`, 테스트는 제외하고, 오류가 나면 수정을 허용한다 | 거절 직후 쓴 `PLAN.md`는 사용자가 답할 때까지 보류한다. 끄는 이름: `orchestrate` |
| [workbench_router.py](../../setup/hooks/workbench_router.py) (`UserPromptSubmit`) | 일상어 요청을 `/idea`, `/fix`, `/check`, `/hf-models`, `chief-orchestrator`로 안내하고, 다른 작업 모드에 맞는 요청이면 세션·모드당 한 번 알린다. 슬래시 명령과 일반 요청에는 조용하다 | 키워드 매칭이라 놓치거나 잘못 잡을 수 있다. 끄는 이름: `router` |
| `autoCompactWindow: 200000` | 대화가 1M까지 커지는 것을 막는다 | 오래된 세부가 요약된다 |
| `MAX_MCP_OUTPUT_TOKENS: 12000` | 큰 MCP 결과를 제한한다 | 큰 결과가 나뉘어 온다. `install.py`만 정하며 플러그인은 정할 수 없다 |

## `--lean`
[10](10-token-saving.md)의 표 전부. 기능(내장 스킬, workflows, Artifacts, claude.ai 동기화)을 빼므로 그 표를 먼저 읽는다. 이미 정한 키는 안전 프로필이 넣은 `autoCompactWindow`까지 그대로 둔다. 150000을 원하면 새 설정에 `--lean`으로 설치하거나 값을 고친다.

## `--stop-gate` (선택)
[workbench_stop.py](../../setup/hooks/workbench_stop.py)를 더한다. 턴에서 코드 파일(`.md`, `.json` 같은 메모 제외. 단 document 모드는 `.md`, `.txt`, `.rst`도 센다)을 고치고 마지막 수정 뒤 테스트·빌드·린트·스크립트를 돌리지 않았으면(둘러보는 명령은 치지 않는다), 확인을 돌리거나 검증 안 한 것을 말하라고 한 번 묻는다. 두 번 연속 막지는 않는다(`stop_hook_active`). 드물게 걸리고(아래) 늦을 수 있는 기록으로 판단해서 기본값이 아니다.

## `--modes` (선택)
`/coding`, `/document`, `/research`, `/data`, `/mode-default`, `/mode-reset`과 스크립트 `mode_backup.py`, 모드별 도우미(`code_map.py`, `doc_lint.py`, `research_ledger.py`, `data_profile.py`)를 `~/.claude/skills`에 복사한다. `--check`가 비교하고 `--uninstall`이 지운다. 모드 전환은 바꾸기 전에 `~/.claude/mode-backup.json`에 기록하고(이전 기록은 `mode-backup.history/`), 끈 스킬은 `skills-off/`로 옮기며, 이미 있는 폴더는 덮어쓰지 않는다. `/mode-reset`은 전환이 켠 것을 끄고, 옮긴 스킬을 되돌리고, 모드를 지운다. orphan과 충돌을 보고한다(`--include-orphans`는 기록 없는 스킬도 되돌리고, `--clear-cache`는 리서치 캐시를 지우고, `--dry-run`은 계획만 보여 준다). `/mode-default`는 기준 상태로 되돌리지만 지운 캐시는 복구하지 않는다. `--uninstall`은 이 기록과 옮긴 스킬을 그대로 두므로 먼저 `/mode-reset`을 실행한다.
`/document`, `/research`, `/data`는 `implementer`, `debugger`, `architect` 에이전트 중 그 모드에 필요 없는 것을 확인하는 계획에 넣어 `agents-off/`로 옮긴다(`/coding`은 자기 계획에서 되돌리고, `--check`와 `--uninstall`은 옮긴 곳까지 따라간다). `/mode-reset --include-orphans`는 기록 없는 스킬과 에이전트도 되돌린다. `mode_backup.py`는 전환 한 번을 명령 한 번으로도 처리한다(`plan-mode`, `apply-plan`, `undo-plan`, `reset-exec`, `render-cards`, 모두 `--dry-run` 지원). 플러그인 켜기·끄기는 `--scope user`만 쓰고 제거하지 않으며, OAuth 로그인·claude.ai 웹 토글·user 범위 밖 항목은 `manual_only`로 남겨 직접 하게 한다. 설치와 켜기는 새 세션부터 적용된다. `python tools/catalog_view.py --html OUT [--lang ko|en] [--open]`은 모드 카탈로그를 네트워크 없는 단일 HTML 카드 페이지로 만든다(터미널은 이미지를 못 보여 준다).

## `--agents` (선택)
[templates/basic](../../templates/basic)의 작업 크기별 팀을 `~/.claude`에 복사해 모든 프로젝트에서 쓰게 한다: `agents/chief-orchestrator.md`, `architect.md`, `debugger.md`, `guide.md`([22](22-orchestrator.md)), `agents/scout.md`(haiku), `agents/implementer.md`(sonnet), `agents/reviewer.md`(sonnet, 위험한 diff에는 opus), `agents/web-reader.md`(sonnet, 웹 페이지에서 답만 돌려줌), `/orchestrate`, `/start`, `/safe-ask`, `/handoff`, `/kit-init`, `/hf-models`, `/fix`, `/check`, `/idea` 스킬. `/document`와 `/coding` 명령은 https://github.com/nkangmin/claude-code-usage-line-mode 로 옮겼다(플러그인 `usage-line-mode`, `claude plugin install usage-line-mode@claude-code-usage-line-mode`로 설치). 훅처럼 매니페스트에 기록되고, `--check`가 수정을 보고하며 `--uninstall`이 지운다. 프로젝트에 같은 이름의 에이전트가 있으면 그쪽이 이긴다. [12](12-model-selection.md) 참고.

## 전체 구성 (만든 사람이 쓰는 그대로)
이 킷을 만든 컴퓨터가 쓰는 구성이다. 단계마다 선택이다.
1. `python3 install.py --apply --lang ko --agents`(규칙, 훅, 팀, 스킬) 후 `python3 install.py --check`.
2. Node.js 22.20+(관리자 권한 없이 설치하는 법은 [08](08-skills.md)) 후 `npx skills add vercel-labs/skills -s find-skills -g -a claude-code`(SKILL.md를 먼저 읽고, `-y` 없이).
3. claude.ai나 데스크톱 앱의 커넥터: Hugging Face는 켜고, 나머지는 작업에 필요할 때만([07](07-mcp.md)).
4. Intel Mac에서 Hugging Face 모델을 로컬로 돌릴 때: 따로 만든 Python 3.12 가상환경(예: `uv python install 3.12`)에 `torch`, `transformers<4.50`, `numpy<2`. `/hf-models`가 먼저 확인한다.
일부러 저장소에 넣지 않은 것: `~/.claude/CLAUDE.md`의 개인 줄, 테마·알림 설정, 로그인.

## 훅 끄기
`WORKBENCH_DISABLED_HOOKS`에 `guard`, `read`, `context`, `trim`, `nudge`, `scope`, `session`, `compact`, `stop`, `fastcheck`, `editguard`, `orchestrate`, `originals`, `mcptrim`, `usage`, `notes`, `brain`, `router` 또는 `all`을 넣는다. 예: `settings.json`의 `env`나 셸에서 `WORKBENCH_DISABLED_HOOKS=nudge,stop`. 훅은 설치된 채로 아무것도 하지 않고 끝난다.

## 이벤트당 프로세스 하나
`workbench_dispatch.py <event>`(이벤트 `pre-bash`, `pre-edit`, `post-bash`, `user-prompt`, `stop`, `session-start`)는 그 이벤트의 훅을 파이썬 프로세스 하나로 실행한다: pre-bash 2→1, pre-edit 2→1, user-prompt 3→1, session-start 2→1. 한 훅의 오류가 다른 훅을 막지 않는다. 개별 훅 파일은 단독으로도 동작하고 `WORKBENCH_DISABLED_HOOKS`도 같다. 기존 항목과 디스패처 항목이 함께 돌면 훅이 두 번 실행되므로 `tools/doctor.py`가 경고한다. 압축 뒤 진행 파일은 신뢰한 프로젝트에만 넣는다. 기존 설치 위에 `install.py --apply`를 다시 실행하면 옛 훅 항목이 디스패처로 바뀌고, 수정하지 않은 `CLAUDE.md` 규칙 블록도 그 자리에서 갱신된다(`--lang`을 주지 않으면 언어 유지). 직접 고친 블록은 그대로 두고 안내만 한다. 알려진 한계: Bash로 쓰는 파일은 편집 훅을 우회하고, Claude가 직접 쓴 `PLAN.md`도 계획으로 인정된다([22](22-orchestrator.md)).

## 일부러 넣지 않은 것
- **샌드박스**(`sandbox.enabled`): Bash에 가장 강한 보호지만, 보통 도구를 막을 수 있고 Linux에서는 추가 패키지가 필요해 기본으로 켜지 않는다. [sandboxing 문서](https://code.claude.com/docs/en/sandboxing)와 [04](04-permissions-sandbox.md) 참고.
- **기본 모델과 effort:** 요금제와 일에 따라 다르다. 고르는 법은 [12](12-model-selection.md).
- **외부 명령 재작성기, 플러그인, MCP 서버:** 각각 믿어야 할 코드가 늘어난다.

**진단** `python3 tools/diagnose.py`는 세션별 재읽기 비용 배수, 인계 비용 추정(초기화 5번부터, 그 전에는 가정값), 서브에이전트 라우팅과 병렬 정도도 보고한다(모델별 표 이름은 "subagent API replies by model").

**다른 훅 측정** `python3 tools/session_replay.py`는 같은 기록을 넛지와 Stop 훅에 재생하고 압축 횟수를 센다(읽기 전용).

**준비된 평가 세트** [evals/](../../evals)에 숨긴 테스트가 있는 작은 일반 과제 9개(버그 수정 2, 기능 2, 어려운 것 5)가 있다. 단위 테스트가 각 시작 프로젝트는 숨긴 테스트에 실패하고 참고 답안은 통과하는지 확인한다. `python3 tools/eval_run.py evals/tasks.jsonl --run -k 3 --keep failed/`로 돌리고, 실패한 시도의 결과를 남긴다. `--plugin-dir <폴더>`는 시도마다 그 플러그인을 불러오고, `--allow`는 허용할 도구를 더한다(예: `'Bash(python3 -m unittest *)'`).

**일반 기준값 (기기 한 대, 2026-12-05)** `evals/`의 과제 4개, 워크벤치 설치 상태, 기본 모델, k=3: 12번 모두 통과(pass^3 100%), 약 4.5분. 두 설정을 가르기에는 너무 쉽다. 규칙이나 훅을 비교하기 전에 더 어려운 과제가 필요하다.

**내 평가 세트 만들기** `python3 tools/eval_mine.py`는 내가 교정하거나 중단한 턴을 `~/.claude/workbench-evals/candidates.jsonl`에 모은다(대화 글이 들어 있어 저장소 밖에 둔다). 진짜 실패 20~50개를 손으로 골라 `{"id", "prompt", "dir", "check"}`로 쓰고, `python3 tools/eval_run.py tasks.jsonl --run -k 3`이 pass@k와 pass^k를 보고한다. 시도마다 `dir`의 임시 사본에서 `claude -p`를 돌리므로 Claude 사용량이 든다. `--run` 없이는 횟수만 센다.

**첫 기준값 (기기 한 대, 2026-12-05)** 모은 후보 21개에서는 쓸 수 있는 과제가 없었다. 대부분 실패가 아니었거나, 셸 확인으로 판정할 수 없는 화면·외부 서비스 작업이었다. 그래서 이 저장소 자체 기록에서 과제 3개를 잘라냈다. 가드 커밋의 부모에서 시작해 변경을 설명하고, 그 커밋의 테스트 사례를 Claude에게 숨긴 채 판정한다(확인: 부모는 실패, 실제 커밋은 통과). 워크벤치 설치 상태, 기본 모델, k=3: `guard-discard` PPP, `guard-secrets` ..P, `guard-quoted` PPP, 즉 pass@3 100%, pass^3 67%, 약 15분. 한 영역의 과제 3개는 설정을 비교하기에 너무 적고, 실패한 시도는 살펴보지 않았다(당시엔 임시 사본이 지워졌다. 지금은 `--keep`).

**가드 측정** `python3 tools/guard_replay.py`는 `~/.claude/projects/`의 과거 Bash 명령을 가드에 재생해(읽기 전용) 얼마나 자주 물을지와 맞은 글자를 보여준다. gstack의 가드 재생에서 온 아이디어.

## 확인한 것과 안 한 것
- 이 문서를 쓴 기기에서 가드 재생: 서로 다른 명령 1,614개 중 40개(2.48%)에서 물었다(새 `checkout`/`restore`/`-exec rm` 포함 모든 패턴). 대부분 실제 `rm -rf`였고 임시 폴더가 많았다. 약 4개는 명령이 아니라 `grep` 패턴, heredoc, 메시지 속 글자에 맞았다.
- 따옴표 안 글자와 임시 폴더 삭제를 무시한 뒤 같은 1,669개에서: 53개(3.18%) → 37개(2.22%). 여전히 묻는 것: 변수(`"$T"`)나 프로젝트 폴더의 `rm -r`, 코드도 실행하는 명령(`python3 -c`, `bash`) 속 따옴표 글자. 일부러 유지한다.
- 2026-12-05 다시 재생(이 키트 개발 기록을 포함한 2,048개): 103개(5.03%), 재귀 삭제 53, 비밀 읽기 44. 비밀 읽기 대부분은 Python heredoc 안에 글자로 쓴 `.env`인데, 같은 명령이 코드도 실행해서 원문 그대로 검사되었다. 큰따옴표 안 `"$HOME/.ssh/..."` 검사를 더해 1개 늘었다.
- 2026-12-05 가드 개선 뒤(따옴표를 왼쪽부터 한 번에 해석, heredoc 본문 안에만 쓴 `bash`·`-c`는 더 이상 원문 검사를 부르지 않고, 작은따옴표 밖의 명령 치환 `$(`·백틱은 원문 검사를 부름, 위의 새 패턴) 명령 2,331개에서: 전 129개(5.53%), 후 87개(3.73%). 없어진 것은 heredoc, 커밋 메시지, `grep` 패턴 안의 글자였고, 늘어난 2개는 `$(...)`를 쓰는 명령 안의 `rm -rf` 글자였다.
- **켜고 끈 A/B** (2026-12-05, 평가 과제 9개 × 3회, Sonnet. 같은 CLI에서 이 킷의 `~/.claude`와 `--setting-sources project,local` 비교): 킷 27/27 통과, 없을 때 24/27(놓친 3회 모두 hard-expression-eval). 회당 평균 토큰 112.9k 대 148.8k(−24%), 비용 $0.133 대 $0.150(−11%), 턴 6.1 대 5.8. 9개 중 8개 과제에서 토큰이 적었다(hard-money는 172.6k 대 141.8k). 한계: 한 대의 컴퓨터, 과제당 3회. 실행 도중 find-skills 스킬이 `~/.claude`에 설치되어 뒤쪽 킷 시행 일부에 들어갔다.
- **우회 모음** [tests/guard_corpus.jsonl](../../tests/guard_corpus.jsonl): 위험한 형태 312개(`\rm`, `command rm`, `git -C x push -f`, `+refspec`, `bash <(curl ...)`, 절대 경로 `/Users/me/.ssh`, PowerShell 등). 가드는 296개(95%)에서 묻는다. 놓치는 16개는 이유와 함께 적어 두었다(`perl -e`, `truncate`, `sh`로 넘긴 base64, 따옴표 밖의 이스케이프된 따옴표 등). 평소 명령 192개는 묻지 않아야 하고, 하나도 묻지 않는다. 단위 테스트가 세 목록을 지킨다.
- 이 기기의 기록 151개로 세션 재생: Bash 실패 108번 중 넛지는 3번 걸렸을 것이다. 503턴 중 Stop 게이트는 1번(0.2%) 막았을 것이다. 10세션에서 압축 57번. 평가 후보 수집기는 후보 21개(교정 19, 중단 2)를 찾았고 일부는 실패가 아니라("아니, 괜찮아") 검토가 필요하다.
- 그 기기에서 `--check`는 설치된 가드가 저장소보다 오래된 것을 찾았다.
- 확인 안 함: 넛지, compact, Stop 훅이 결과를 바꾸는지, 위 기준값들이 일반화되는지. `settings.json`의 `env`가 훅에 닿는다는 것은 추론이다. 훅은 프로세스 환경을 물려받고 Bash에서 그 값이 보였지만 문서에는 없다.
- 확인함: 단위 테스트(`python3 -m unittest discover -s tests`)를 macOS의 Python 3.9와 3.13에서. 실제 CLI 세션에서 `.env` 읽기는 거부되었고 `git reset --hard`는 가드가 멈췄다.
- Windows, macOS, Linux: 단위 테스트, 문서 검사, `--lean` 설치와 제거가 [GitHub Actions](../../.github/workflows/test.yml)에서 푸시 뒤에 돈다. 최신 변경은 Windows와 Linux에서 돌려 보지 않았고 CI도 아직 돌지 않았다. Claude Code 자체는 Windows와 Linux에서 돌려 보지 않았다.
- 확인 안 함: 데스크톱 앱, 규칙이 답의 품질을 높이는지.

