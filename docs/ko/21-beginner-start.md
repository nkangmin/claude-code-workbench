# 21. 초보자 5분 시작

## 1. 설치 (1분)
Claude Code와 Python 3, git이 필요하다. Windows는 [Git for Windows](https://git-scm.com/download/win)도 설치한다. Claude Code 입력창에 한 줄씩 넣는다:
```text
/plugin marketplace add nkangmin/claude-code-workbench
```
```text
/plugin install workbench@claude-code-workbench
```
```text
/plugin install workbench-modebar@claude-code-workbench
```
그다음 새 세션을 연다.

## 2. 첫 명령 (2분)
내 프로젝트 폴더에서 `claude`를 켜고:
```text
/workbench:start
```
같은 이름의 다른 명령이 없으면 `/start`만 쳐도 된다. 프로젝트 구조, 안전 점검(비밀 파일 읽기를 막는 deny 규칙, `.gitignore`, CLAUDE.md, git, git이 이미 추적하는 비밀 파일, 권한 모드), 바로 써 볼 프롬프트 3개, 기본 조작을 보여 준다. 비밀 파일은 열지 않고 프로젝트 파일은 바꾸지 않으며, git에는 추적하는 파일 목록만 묻는다. 추적 중인 비밀 파일이 있으면 `git rm --cached` 방법을 알려 준다(이전 커밋에는 남으므로 키를 교체한다). `bypassPermissions`는 경고하고 `acceptEdits`를 제안할 수 있다. 고칠 것은 단계마다 `예`를 받고, 승인한 단계만 한다. 코치 모드 설정만 Claude 설정 폴더에 저장한다. (`install.py`로 설치했다면 `--agents`가 있어야 `/start`가 생긴다.)

## 3. 다섯 가지 막막함
| 상황 | 할 일 |
|---|---|
| 뭐라고 써야 할지 모름 | `/start`의 예시를 그대로 복사한다. 또는 "이 프로젝트가 뭘 하는지 설명해줘" |
| "다 고쳐줘", "이거 좀 손봐줘"라고 해버림 | 고치기 전에 목표, 바꿀 파일, 위험도를 먼저 보여 준다. 읽고 `응` 또는 `더 좁게`. 표현에 따라 놓칠 수 있으니, 안 나오면 "바꾸기 전에 계획부터 보여줘" |
| 확인 창이 떠서 겁남 | 가드의 확인 창에는 이유와 물어볼 말이 나온다. 모르겠으면 **No**를 누르고 "이 명령이 뭘 하는지 설명해줘" |
| 느려짐, 토큰 경고, 요약됨 | 같은 작업이면 `/compact`, 다른 작업이면 `/handoff` → `/clear` → "Read SESSION_NOTES.md and continue" |
| 다음에 뭘 할지 모름 | "다음에 뭘 하면 돼?" (`guide` 에이전트가 안전한 다음 행동을 알려 준다) |

## 4. 되돌리기
`Esc`는 실행 중인 작업을 멈춘다. `/rewind`는 바꾸기 전 시점으로 돌아간다. git 저장소라면 큰 작업 전에 커밋해 둔다.

## 설명을 쉽게 받고 싶다면
`/start`를 실행하면 코치 모드가 켜져, 변경할 때마다 "무엇을 바꿨고, 어떻게 확인하고, 다음에 뭘 할지"를 쉬운 말로 붙인다(토큰을 조금 더 쓴다). 새 세션에서도 유지되며 `/start off`(플러그인은 `/workbench:start off`)로 끈다. 환경 변수 `WORKBENCH_COACH=1` 또는 `0`은 저장된 설정보다 우선한다.

## 일상어로 말하기
플러그인을 쓰면 명령 이름을 몰라도 된다. "앱을 만들고 싶어", "이 테스트가 실패해" 같은 요청에는 `/idea`나 `/fix`를 안내하는 한 줄이 붙는다(`/check`, `/hf-models`, 결제·로그인·마이그레이션 작업이면 chief-orchestrator도). 슬래시 명령과 일반 요청에는 아무것도 붙지 않는다. 위험한 수정(auth, payment, migration, deploy)이나 한 턴의 세 번째 코드 파일 앞에서는 Claude가 멈추고 먼저 계획하자고 묻는다. 계획, 승인("네"), 오케스트레이터 실행 중 하나가 있을 때까지 가드가 계속 막는다(멈춘 직후 쓴 `PLAN.md`는 답할 때까지 보류된다)([22](22-orchestrator.md)). 설치와 켠 플러그인은 새 세션부터 적용되고, 로그인(OAuth)과 claude.ai 웹 토글은 직접 해야 한다.

카탈로그 팁: `python3 <skills dir>/mode-default/mode_backup.py live-cards --html --open`(설치: `~/.claude/skills/mode-default/`, 플러그인: `${CLAUDE_PLUGIN_ROOT}/skills/mode-default/`)은 실제 상태(켜진/꺼진 스킬·에이전트, 현재 모드)를 검색과 필터가 있는 페이지로 보여 준다. 일상어도 된다. "스킬 목록 보여줘"라고 하면 라우터가 Claude에게 이 명령을 안내한다. 이 저장소를 개발한다면 `python tools/catalog_view.py`도 쓸 수 있다. `plan-mode`는 `--out`이나 `--save-plan`을 줄 때만 계획 파일을 쓰며 프로젝트 안에는 쓰지 않는다.

## 한계
가드와 확인 절차는 실수를 줄이는 장치이지 보안 경계가 아니다([4](04-permissions-sandbox.md), [11](11-hook-guard.md)).
