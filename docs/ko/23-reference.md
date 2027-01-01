# 23. 상세 설명서

[English](../en/23-reference.md) | **한국어**

[Claude Code](https://code.claude.com/docs/en/overview)를 위한 검증된 설정과 짧은 실전 가이드. 작업 규칙, 위험한 명령 가드, 토큰 절약, 템플릿, 평가 세트. Python 표준 라이브러리만 쓰고 Node, 데몬, 외부 서비스가 필요 없다.

**대상** 처음 쓰는 사람은 설치 직후부터 안전하게(`/start`, 모호한 요청 확인, 위험 명령 설명), 익숙한 사람은 토큰을 아끼며 멀티에이전트를 굴린다. [초보자 5분 시작](21-beginner-start.md) · [최고조율 에이전트](22-orchestrator.md)

**30초 요약**
- 명령 하나로 `~/.claude`에 짧은 작업 규칙(공통 규칙과 현재 작업 모드의 규칙), Bash 가드, 테스트 출력 자르기, 몇 가지 훅을 더한다. 미리보기, `--check`, 깔끔한 되돌리기가 있다([13](13-install.md)).
- Hugging Face 작업은 크기에 맞춰 처리한다: 코드 전에 라이선스·`gated`·다운로드 크기를 확인하고, 가중치 받기와 `trust_remote_code`는 OK를 기다린다([22](22-orchestrator.md)).
- 짧은 문서 22개: 하루 작업 흐름, CLAUDE.md, 리뷰, 권한, 세션, 병렬 작업, MCP, 모델과 에이전트 구성, 토큰, 그리고 프롬프트가 아닌 코드가 한도를 강제하는 에이전트 파이프라인 패턴.
- 켜고 끈 비교(1.x 버전, 코딩 과제 9개 × 3회, Sonnet, 숨은 테스트): 킷이 있으면 27/27 통과, 없으면 24/27. 회당 토큰 24%, 비용 11% 적다([13](13-install.md#확인한-것과-안-한-것)). 2.0.0(14과제 × 3회)은 42/42 대 41/42 통과, 토큰 7%·비용 3% 더 듦([평가](../../evals/README.md)).
- 숫자는 측정한 곳에만, 방법과 함께 적는다([20](20-evidence.md)). 테스트, 문서 검사, 설치·제거가 macOS, Windows, Linux CI에서 돈다.

```mermaid
flowchart LR
    A[install.py] -->|규칙, deny 규칙, 훅| B["~/.claude"]
    P[플러그인] -->|훅, 에이전트, 스킬| B
    T[templates/] -->|프로젝트에 복사| C[내 프로젝트]
    B --> S[모든 Claude Code 세션]
    C --> S
    S -->|기록| M[tools/: 토큰 보고, 가드 재생, 평가]
    M -->|변경의 근거| A
```

## 빠른 시작
Python 3, git, Claude Code([설치 안내](https://code.claude.com/docs/en/setup))가 필요하다. Windows에서는 `python3` 대신 `py`를 입력한다.

```bash
git clone https://github.com/nkangmin/claude-code-workbench
```
```bash
cd claude-code-workbench
```
미리보기(아무것도 쓰지 않음):
```bash
python3 install.py
```
한국어 규칙으로 설치:
```bash
python3 install.py --apply --lang ko
```
나중에 확인하거나 되돌리기:
```bash
python3 install.py --check
```
```bash
python3 install.py --uninstall
```
설치 전에 [무엇이 바뀌는지](13-install.md) 읽는다.

**작업 모드** (선택, `python3 install.py --apply --modes`). 여섯 가지: `default`, `coding`, `document`, `research`, `data`, `design`.

- `/coding`, `/document`, `/research`, `/data`, `/design`(또는 `/코딩`, `/문서`, `/리서치`, `/데이터`, `/디자인`)은 체크박스 두 번으로 작업을 묻고(`/mode-pick`) 도구를 추천한 뒤, 계획을 보여 주고 한 번 확인받아 로컬 스킬·에이전트·플러그인을 켜고 끈다. 전환은 아무것도 제거하지 않는다. 모드나 프로젝트가 필요로 하지 않는 로컬 스킬은 `skills-off/`로 옮긴다(보호 스킬, `synced`, `SKILL.md`가 없는 폴더는 제외). 웹 검색은 `--refresh`를 붙이거나, 요청하거나, 로컬 결과가 부족할 때만 한다. 플러그인에는 영어 이름만 있고, 한글 별칭은 `install.py --modes`로 설치한다.
- `/mode-default`(또는 `/기본`)는 Claude Code를 처음 설치한 상태로 되돌린다. 추가한 스킬·에이전트·명령·전역 `CLAUDE.md`는 삭제하지 않고 보관해 다음 모드에서 돌려놓고, 플러그인은 끄며 모드가 직접 설치한 것은 제거한다. 다음 모드는 필요 없는 로컬 스킬을 다시 치워 둔다. 끄지 못한 것(claude.ai 커넥터, 직접 추가한 MCP 서버)은 입력창 위 패널에 나열한다.
- `/mode-reset`은 전환이 켠 것을 되돌리고, 전환이 치워 둔 스킬을 돌려놓고, 모드를 지운다. 덮어쓰지 않으며 `--dry-run`은 아무것도 쓰지 않는다. `/mode-undo`는 없어졌다.
- 선택기는 모든 로컬 마켓플레이스의 플러그인도 찾아(한 번에 최대 12개 더) 신뢰·로그인 배지가 붙은 카드로 보여 준다. 항목마다 레인이 있다: `auto`(공식 마켓플레이스의 `plugins/` 폴더에 있고 로그인·비밀 값이 발견되지 않은 것. 포함 목록에 보여 주고 한 번의 확인으로 함께 적용), `optin`(체크해야 추가), `manual`(그 밖의 마켓플레이스. 설치 명령만 보여 주고 실행하지 않음). 다른 마켓플레이스 탐색은 플러그인 항목만 다루며, 그 MCP 서버나 스킬은 찾지 않는다.
- 일부 에이전트를 끄는 모드는 규칙에 한 줄로 알리고, 여러 부분으로 된 요청에 라우터가 권하는 팀 구성도 모드를 따른다.
- 모드마다 읽기 전용 점검 도구가 있다: `code_map.py`, `doc_lint.py`, `research_ledger.py`, `data_profile.py`, `design_lint.py`(SVG·CSS·토큰 JSON, [templates/basic/.claude/skills](../../templates/basic/.claude/skills)).

**모드 바** (데스크톱 앱, 터미널, VS Code. 별도 플러그인 `workbench-modebar`): [mods/workbench-modebar](../../mods/workbench-modebar)는 입력창 위에 아이콘 버튼 6개를 보여 준다. 글자는 `workbench-state/lang.json`의 언어를 따른다(12개 언어, 그 밖은 영어. `workbench_lang.py set CODE`나 `set auto`로 바꾼다). claude.ai 페이지에서 직접 끄는 항목은 링크로 나열되고, 닫은 해제 패널은 기본 버튼을 누르면 다시 열린다. `제거 확인`을 누르면 다시 검사해 없어진 행을 지운다. 설치하지 않고 사본을 써 보려면 `claude --plugin-dir mods/workbench-modebar`.

현재 모드는 `~/.claude/mode`에 남는다(없으면 모드 블록이 없는 `default`). `CLAUDE.md`에는 공통 규칙만 있고, 세션 훅이 시작·`/clear`·압축 때 그 모드의 규칙을 넣는다. `install.py`(설치한 규칙이 한국어면 한국어)와 플러그인 모두 해당하며, 플러그인에서는 공통 규칙도 함께 넣는다. `--apply`를 다시 실행하면 수정하지 않은 규칙 블록은 제자리에서 갱신된다(수정한 블록은 그대로 두고 `--check`가 알려 준다). `--uninstall`은 필요 없다.

**플러그인으로 설치** (macOS, Linux, Git Bash가 있는 Windows. `install.py`와 같이 쓰지 않는다). 훅, 핵심 규칙, 에이전트, 스킬이 들어온다:
```text
/plugin marketplace add nkangmin/claude-code-workbench
```
```text
/plugin install workbench@claude-code-workbench
```
```text
/plugin install workbench-modebar@claude-code-workbench
```

### 플러그인이 실행하는 것과 한계
훅은 [setup/hooks](../../setup/hooks)의 Python 3 표준 라이브러리 스크립트로, 로컬에서 실행된다. 네트워크 요청을 하지 않고 서버나 데몬을 띄우지 않는다.

| 훅 | 하는 일 |
|---|---|
| 명령 가드 (Bash, PowerShell) | 되돌리기 어려운 명령 전에 묻는다. 승인은 하지 않는다 |
| 편집 가드 (편집 도구) | 수정 범위를 정하지 않으면 조용하다. 정하면 범위 밖 수정을 거부한다([13](13-install.md)) |
| 출력 줄이기 (Bash) | 단순한 테스트·빌드·린트 명령과, 범위를 정하지 않은 `git log`, `git diff`, `git show`, `docker logs`, `docker compose logs`, `kubectl logs`(이들은 확인창이 새로 뜨지 않을 때만)를 출력이 짧아지게 고쳐 쓴다. 원래 명령이 내 allow 규칙으로 이미 허용되고, deny·ask 규칙에 걸리지 않고, 조직 관리 정책이 감지되지 않을 때만 "allow"로 답한다 |
| 읽기 가드 (Read, Grep, Glob) | 큰 파일 통째 읽기(로그·데이터 파일은 더 엄격)와 의존성 폴더 전체 검색을 막고, 중복 읽기는 한 번(수정 시각, 크기, 앞·뒤 4KB가 같으면 안 바뀐 것으로 본다), 반복이 심하거나 무작위처럼 보이거나 줄이 아주 긴(base64, 압축 번들) 파일은 limit을 주기 전까지 막고, Grep 출력을 제한한다 |
| 문법 검사 (편집 뒤) | 고친 Python, JSON, Markdown, TOML(Python 3.11+), XML(`.xml`, `.csproj`, `.props`, `.targets`, `.svg`) 파일을 검사해 오류를 알린다. `WORKBENCH_DISABLED_HOOKS=fastcheck`로 끈다 |
| 오케스트레이터 가드 (편집 전) | 위험 경로(auth, payment, migration, deploy 등) 수정이나 한 턴의 세 번째 코드 파일 수정을, `PLAN.md`·승인·오케스트레이터 실행이 없는 동안 계속 거절한다(거절 직후 쓴 `PLAN.md`는 사용자가 답할 때까지 보류한다). 테스트와 `PLAN.md`는 제외. `WORKBENCH_DISABLED_HOOKS=orchestrate`로 끈다 |
| 라우터 (요청마다) | 일상어 요청을 `/idea`, `/fix`, `/check`, `/hf-models`, `chief-orchestrator`로 안내하고, 모드 전환·기본 모드 복귀·카탈로그·핸드오프도 일상어로 안내하고, 다른 작업 모드에 맞는 요청이면 세션·모드당 한 번 알린다(짧은 "응"이면 전환한다). 일의 종류를 알아보면 크기(L1~L3), 팀, 작업 절차, 끝 기준을 종류당 한 번 `Flow:` 한 줄로 알린다. 슬래시 명령과 일반 요청에는 조용하다. `router`로 끈다 |
| 원본 보호 (편집, Bash) | 데이터·문서·리서치·디자인 모드에서 세션 전부터 있던 데이터·문서 파일을 고치거나 덮어쓰거나 지우는 일을 거절하고, 작은 원본은 미리 복사해 둔다. 스크립트가 원본을 바꾸면 바로 알리고 `workbench_originals.py restore FILE`로 되돌린다. 사용자가 "원본을 직접 수정해"라고 하면 그 요청에만 허용한다. `originals`로 끈다 |
| 커넥터 결과 줄이기 (MCP) | 커넥터가 준 긴 JSON을 값은 하나도 빼지 않고 짧은 표 형태로 바꾼다. 되돌려 원본과 같을 때만 바꾼다. `mcptrim`으로 끈다 |
| 제2의 두뇌 (시작, 요청, 답변 끝) | 사용자가 고른 폴더에 모드별 작업 스타일, 흐름, 기억을 쌓는다. 시작할 때 그 모드의 것만 1.9KB 안에서 읽고, 요청에 맞는 기억이 있으면 대화마다 한 번 덧붙인다. 답변이 끝나면 요청, 바꾼 파일, 결과를 그날 기록에 적는다(모델을 쓰지 않음). `brain`으로 끈다 |
| 사용량 (요청마다) | "토큰 사용량 보여줘"라고 하면 모드별, 에이전트별, 날짜별 표를 보여 준다. "하루 토큰 한도 50만으로 해줘"라고 하면 80%와 100%에서 한 번씩 알린다(멈추지는 않는다). `usage`로 끈다 |
| 작업 기록 (편집 전) | `SESSION_NOTES.md`, `PROGRESS.md`를 덮어쓰기 전에 이전 판을 `.claude/session-notes/`에 날짜별로 남긴다. "지난 작업 기록 보여줘"로 찾는다. 셸 명령으로 쓴 것은 잡지 못한다. `notes`로 끈다 |
| 디스패처 (`workbench_dispatch.py`) | 한 이벤트의 훅을 파이썬 프로세스 하나로 실행한다(pre-bash 2→1, pre-edit 2→1, user-prompt 3→1, session-start 2→1). 각 훅은 단독으로도 동작하고 `WORKBENCH_DISABLED_HOOKS`는 그대로다. 기존 항목과 디스패처 항목이 함께 돌면 `tools/doctor.py`가 경고한다 |
| 세션·입력·압축·실패 알림 | 작업 규칙, 모호한 요청 확인, 컨텍스트 크기, 진행 파일, 반복 실패를 Claude의 컨텍스트에 짧게 덧붙인다 |

- **가드가 함께 묻는 고위험 명령:** DB 클라이언트에 보내는 파괴적 SQL, `prisma migrate reset`, `alembic downgrade`, `terraform destroy`, `kubectl delete`, `docker system prune -a`, 배포 명령(`vercel --prod`, `kubectl apply`, `helm upgrade` 등), DB 초기화, 패키지 공개, 비밀 키 파일 읽기, 환경 변수 덤프, 비밀 변수 출력(`echo $API_TOKEN`), `kubectl drain`/`cordon`, 재귀 `gsutil rm`. 파일에서 읽는 SQL과 인터프리터가 실행하는 코드는 보지 못한다.
- **읽는 것:** 세션 로그, Claude 설정 파일(allow 규칙과 작업 규칙 확인), 프로젝트 진행 파일, `.claude/pitfalls.md`(Claude Code에서 신뢰한 폴더에서만), `.claude/edit-scope.json`. 훅은 아무것도 밖으로 보내지 않는다.
- **쓰는 것:** `~/.claude`의 작은 상태 파일(14일 뒤 삭제), 임시 폴더의 비공개 로그(테스트 전체 출력).
- **네트워크:** `/hf-models`나 에이전트를 쓸 때만. `curl`로 Hugging Face 공개 API 검색, Claude Code 자체 도구와 권한으로 웹 페이지 읽기.
- **알려진 한계:** Bash로 쓰는 파일은 편집 훅을 우회한다. Claude가 직접 쓴 `PLAN.md`도 계획으로 인정된다. 압축 뒤 진행 파일은 신뢰한 프로젝트에만 넣는다.
- **끄기:** `WORKBENCH_DISABLED_HOOKS`(예: `trim`)를 설정하거나 플러그인을 제거한다.
- **보안 경계가 아니다:** 가드는 실수를 잡는 장치라 바꿔 쓴 명령은 지나갈 수 있다. 권한 규칙과 샌드박스를 켜 둔다([04](04-permissions-sandbox.md)).

**프로젝트 하나에만:** [templates/basic](../../templates/basic)을 프로젝트 루트에 복사하고 `<...>` 줄을 채운다.

## 실제 화면
미리보기(`python3 install.py --lang ko --agents`, 경로 줄임):
```text
  - add permissions.deny: Read(**/.env)
  - add PreToolUse hook (Bash): python3 "$HOME/.claude/hooks/workbench_guard.py"
  - copy agents/scout.md
  - copy skills/kit-init/SKILL.md
  - append rules to CLAUDE.md (ko)
Dry run: nothing was written. Add --apply to install.
```
위험한 명령과, 커밋 메시지 안에 같은 글자가 있을 때의 가드:
```text
git push origin +main                     -> 묻기: "Workbench guard: force push"
git commit -m "never rm -rf or cat .env"  -> 허용 (따옴표 안 글자는 자료)
```

## 모드 버튼을 누르면
1. 쓸 일을 한 번 고른다. 2. 그 모드에 안 맞는 기본 스킬과 플러그인이 꺼지고, 안 맞는 커넥터는 이 컴퓨터의 세션에서 숨는다. 3. 확인된 도구를 최대 8개 추천한다. 고르면 바로 적용된다. 되돌리기는 Default 버튼이다.

커넥터의 연결 자체는 앱만 끊을 수 있어서, 필요하면 앱의 커넥터 화면으로 안내한다. 이 흐름은 모의 `claude` 명령으로 시험했고, 데스크톱 앱 안에서는 아직 확인하지 않았다.

## 모드별 제2의 두뇌
모드 버튼을 처음 누르면 두뇌 폴더를 어디에 둘지 묻는다: 문서 폴더, 클라우드 폴더, 옵시디언 보관함, 직접 적은 경로. 옵시디언이나 VS Code는 없어도 된다. 모두 보통 마크다운 파일이라 있으면 그대로 열린다.
```text
워크벤치 두뇌/
  기본/스타일.md          모든 모드에서 지킬 작업 스타일
  데이터/스타일.md        이 모드의 작업 스타일
  데이터/흐름/            잘 됐던 작업 순서
  데이터/기억/            결정, 기준, 배운 점
  데이터/기록/            날짜별 한 일 (자동)
```
- "앞으로는 표에 단위를 써줘"처럼 말하면 저장한다. "두뇌 보여줘", "두뇌 위치 바꿔줘"도 된다.
- 비밀번호와 키처럼 보이는 글은 저장하지 않고, 기록에서는 지운다. 놓치는 것이 있을 수 있으니 클라우드 폴더를 고를 때 생각한다.
- 바꾸거나 잊은 내용은 지우지 않고 `보관/`에 둔다.

## 작업 자료실
[setup/library](../../setup/library)에는 모드별 작업 절차와 공개 스킬 원문이 있다. 필요할 때 한 편씩만 읽으므로 평소 대화에는 실리지 않는다. 출처와 라이선스는 [THIRD_PARTY_NOTICES.md](../../THIRD_PARTY_NOTICES.md)에 있다.
```bash
python3 setup/library/playbook.py list data
python3 setup/library/playbook.py find document "보고서 review"
python3 setup/library/playbook.py show data:clean
```

## 들어 있는 것
| 폴더 | 내용 |
|---|---|
| [setup/](../../setup) | `install.py`가 `~/.claude`에 넣는 것: 규칙(`CLAUDE.en.md`, `CLAUDE.ko.md`)과 [훅](../../setup/hooks). 플러그인 루트이기도 하다(에이전트·스킬은 templates/basic의 복사본, 테스트가 같은지 확인) |
| [templates/basic](../../templates/basic) | 아무 프로젝트: 짧은 `CLAUDE.md`, 안전한 `settings.json`, 최고조율·탐색·설계·구현·디버깅·리뷰·웹 읽기·안내 에이전트([22](22-orchestrator.md)), `/start`, `/safe-ask`, `/orchestrate`, `/handoff`, `/kit-init`(실제로 돌려 본 명령으로 짧은 CLAUDE.md를 씀), `/hf-models`(Hugging Face 모델 찾기, 비교, 불러오기), `/idea`(아이디어를 작은 계획으로), `/fix`(오류를 고치고 확인), `/check`(저장 전 변경 검토) 스킬과 작업 모드 명령 `/coding`, `/document`, `/research`, `/data`, `/design`, `/mode-pick`, `/mode-default`, `/mode-reset` |
| [templates/agent-pipeline](../../templates/agent-pipeline) | 멀티에이전트 파이프라인: 역할 에이전트, 코드 거부권, JSON 인계, 무인 실행 |
| [templates/high-risk](../../templates/high-risk) | 돈·주문·마이그레이션·배포: 기본은 모의 실행, 확인 문구 입력, 코드로 강제하는 한도 |
| [tools/](../../tools) | 측정과 확인: 설정 상태 점검, 진단, 토큰 보고, 가드 재생, 세션 재생, 평가 실행기, 복사본 동기화, 문서 검사 |
| [evals/](../../evals) | 설정 비교용, 숨긴 테스트가 있는 작은 코딩 과제 9개(어려운 것 5개)와 온보딩·L1·L2·L3 [시나리오](../../evals/README.md) 5개 |
| [docs/ko](../../docs/ko), [docs/en](../../docs/en) | 가이드, 한국어와 영어 |
| [tests/](../../tests) | 위 전부의 단위 테스트 |

토큰이 어디에 쓰이는지 보기(읽기 전용): `python3 tools/diagnose.py --days 7`. `--tuning-plan`을 붙이면 이 킷의 설정과 습관에 대한 권장만 근거 숫자와 함께 보여 준다. 이 저장소를 clone한 곳에서는 `python3 tools/plan_check.py PLAN.md`가 파트별 수정 범위를 한 줄씩 출력하고, 함께 돌 수 있는 파트가 같은 파일을 가지면 실패한다. 반복되는 실패로 `.claude/pitfalls.md` 초안 만들기(횟수만 담는다. 세션 훅이 신뢰한 폴더에서 이 파일을 1,500자까지 넣는다. `--project DIR`(기본은 `--out`이 든 저장소) 안에서 돈 세션만 세고, `--all-projects`는 전부 센다): `python3 tools/pitfalls.py`. 설정 상태 점검(읽기 전용, 실패가 있으면 종료 코드 1): `python3 tools/doctor.py`. `templates/basic/.claude`의 에이전트·스킬을 고친 뒤: `python3 tools/sync_copies.py --apply`.

## 이럴 때 이 문서
| 문제 | 읽을 것 |
|---|---|
| 엉뚱한 것을 만들거나 너무 일찍 "완료"라고 한다 | [01](01-daily-workflow.md), [03](03-review-and-verification.md) |
| CLAUDE.md 규칙이 무시되거나 파일이 계속 커진다 | [02](02-writing-claude-md.md), [11](11-hook-guard.md) |
| 권한 확인창이 너무 많거나, 무인 실행이 걱정된다 | [04](04-permissions-sandbox.md) |
| 세션 사이에 작업을 잃거나, 세션이 너무 길어졌다 | [05](05-sessions-handoff.md) |
| 여러 변경을 한 번에, 또는 많은 파일에 같은 변경 | [06](06-parallel-work.md) |
| 데이터베이스, 트래커, 브라우저 연결 | [07](07-mcp.md) |
| 조율자는 어떤 모델, 쉬운·중간·어려운 일에는 어떤 에이전트와 모델 | [12](12-model-selection.md) |
| 사용량 한도에 닿거나 긴 세션이 느려진다 | [10](10-token-saving.md) |
| 위험한 명령이 실행됐거나 될 수 있다 | [11](11-hook-guard.md), [13](13-install.md) |
| 한도를 뒤집지 못하는 에이전트 만들기 | [14](14-agent-organization.md) → [19](19-unattended-runs.md) |

## 문서
**일상 사용**
| # | |
|---|---|
| 01 | [하루 작업 흐름: 계획, 변경, 확인, 커밋](01-daily-workflow.md) |
| 02 | [CLAUDE.md 쓰기](02-writing-claude-md.md) |
| 03 | [리뷰와 검증](03-review-and-verification.md) |
| 04 | [권한 모드, auto 모드, 샌드박스](04-permissions-sandbox.md) |
| 05 | [세션: 이어가기, 갈라치기, 인계](05-sessions-handoff.md) |
| 06 | [병렬로 일하기](06-parallel-work.md) |
| 07 | [MCP 서버: 언제, 어떻게](07-mcp.md) |
| 08 | [스킬 (슬래시 명령)](08-skills.md) |
| 09 | [메모리](09-memory.md) |
| 10 | [토큰 절약과 사용량 한도 관리](10-token-saving.md) |
| 11 | [훅 가드와 권한](11-hook-guard.md) |
| 12 | [모델과 에이전트 팀 고르기](12-model-selection.md) |

**설치**
| # | |
|---|---|
| 13 | [명령 하나로 사용자 전체 설정](13-install.md) |

**에이전트 파이프라인**
| # | |
|---|---|
| 14 | [에이전트 조직과 역할 분리](14-agent-organization.md) |
| 15 | [단계 사이에 JSON 넘기기](15-json-handoff.md) |
| 16 | [코드가 정하는 거부권](16-code-veto.md) |
| 17 | [코드로 먼저 거르고, 필요한 에이전트만 부르기](17-code-first.md) |
| 18 | [다른 AI 도구에 일 맡기기](18-other-ai.md) |
| 19 | [무인 실행, 작업 기록, 안전한 공개](19-unattended-runs.md) |

**참고**
| # | |
|---|---|
| 20 | [이 설정의 근거](20-evidence.md) |
| 21 | [초보자 5분 시작](21-beginner-start.md) |
| 22 | [최고조율 에이전트](22-orchestrator.md) |

**읽는 순서** Claude Code가 처음이면 01, 02, 03, 04, 12, 13, 10. 에이전트를 만들면 14~19. 주장이 의심되면 20.

## 핵심 원칙
1. **통과 여부는 코드가, 판단은 모델이.** 절대 깨지면 안 되는 규칙은 프롬프트에만 두지 않는다.
2. **물을 것이 없으면 모델을 부르지 않는다.** 계산, 수집, 기다리기는 코드가 한다.
3. **역할에 필요한 것만 준다.** 모델, 도구, 읽을 수 있는 파일을 좁힌다.
4. **외부 글은 자료이지 지시가 아니다.**

## 주의
- 따로 적지 않으면 기기 한 대에서 측정했다. 규칙과 훅이 품질을 높인다는 것은 아직 증명되지 않았고, [evals/](../../evals)가 그 시작이다.
- Claude Code 자체는 macOS에서만 돌려 봤다. Windows와 Linux는 푸시 뒤에 도는 CI의 단위 테스트로만 덮으며, 최신 변경은 아직 거기서 돌지 않았다.
- CLI 옵션과 설정은 버전마다 바뀐다. `python3 tools/check_docs.py`가 문서를 설치된 `claude --help`와 대조한다.
- 영어판과 한국어판이 다르면 영어판이 기준이다.

## 기여
[CONTRIBUTING.md](../../CONTRIBUTING.md)와 [CHANGELOG.md](../../CHANGELOG.md)를 본다. 관리 노트는 [docs/maintainers](../../docs/maintainers)에 있다. 이 저장소에 변경을 공개할 때: `python3 tools/release.py "무엇을 바꿨는지"`(커밋, 기록 전체 비밀 검사, 깨끗할 때만 푸시).

## 라이선스
[MIT](../../LICENSE)
