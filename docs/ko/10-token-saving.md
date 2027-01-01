# 10. 토큰 절약과 사용량 한도 관리

## 전역 설정 (모든 세션)

**원인부터 찾는다** ([token_report.py](../../tools/token_report.py)). 측정한 기기에서는 입력 토큰 대부분이 매우 긴 대화 몇 개에서 나왔다. 전체 입력의 56%가 호출마다 200k 토큰을 넘는 부분이었다.

```bash
python3 tools/token_report.py
```
`~/.claude/projects/`에서 날짜별 호출 수, 입력·출력 토큰을 출력하고, 캐시 쓰기와 읽기를 따로 보여준다. 새 도구 출력은 캐시 읽기보다 비싸게 캐시에 쓰이므로, 출력을 줄이면 토큰보다 비용이 더 준다. [caveman](https://github.com/JuliusBrussee/caveman)은 입력은 16.3% 줄었지만 캐시 쓰기가 57.2% 줄어 비용이 42.9% 낮아졌다고 보고한다(자체 실행, 과제 32개).

`python3 tools/diagnose.py`에는 "Quantitative efficiency" 항목(재읽기 배수, 캐시 적중률, 비용 지수, 신호 대 잡음, 세션당 응답 수, 중복 읽기)이 있다. "estimate"로 표시된 줄은 측정이 아니라 [workbench_math.py](../../setup/hooks/workbench_math.py)의 모델에서 나온 값이다.

**측정함** (CLI, 기기 한 대, 시작 크기만)
- 첫 요청: 약 34,200 → 15,500 토큰. 반복 측정 시 수천씩 차이가 난다.
- 시작 직후 `/context`: 23.8k → 11.4k. 압축 창: 1M → 150k.

**추정, 측정 아님:** 과거 기록을 200k 창으로 재생하면 입력 토큰이 약 70% 줄었다. 압축 자체의 비용은 빠져 있고, 사용량 한도가 같은 비율로 줄지는 않는다.

**긴 세션** (2026-12-05, 기기 한 대, 메인 세션 기록)
- 매 턴이 컨텍스트 전체를 다시 읽는다. 이 키트의 긴 세션에서 마지막 압축 뒤 컨텍스트의 40.5%가 어시스턴트 자신의 Bash 명령 글(긴 heredoc 편집)이었고 21.5%가 그 출력이었다.
- 과거 메인 세션 156개에서 2,000자가 넘는 Bash/Write/Edit 입력이 기록된 전체 글자의 17.0%였고, 각 호출 입력 중 100k 토큰을 넘는 부분이 전체 입력 토큰의 64.1%였다.
- 컨텍스트 알림 훅([13](13-install.md)): 컨텍스트가 100k 토큰을 넘으면, 그리고 50k 늘 때마다 다시, Claude가 프롬프트를 읽기 전에 한 줄을 더한다. 크기, 매 턴 이것을 다시 읽는다는 것, 프롬프트가 다른 작업을 시작하면 `/handoff` 뒤 `/clear`를, 아니면 긴 쓰기는 서브에이전트에 맡기고 명령 출력은 짧게 하라는 제안이다. 100k 아래에서는 40k부터 실패 출력과 긴 결과가 대부분일 때의 사전 경고 한 번 말고는 조용하고, `/clear`나 압축 뒤에는 단계가 처음으로 돌아간다. 알림은 초기화 사이 응답 수도 추정한다([13](13-install.md)). 이 값은 측정이 아니라 모델이다.
- 같은 기록에 재생하면 프롬프트 606개 중 89개(14.7%)에서 말했을 것이고, 100k에 이른 세션은 17개였다. 문턱을 1000으로 낮추고 이어 연 headless 세션이 "Context is about 31k tokens..."를 받았다.
- 규칙 한 줄이 짝을 이룬다: 가장 짧은 고유 앵커로 편집하고, 긴 쓰기(문서, 여러 파일)는 서브에이전트에 맡기고, 명령 출력을 제한하고, 무관한 작업이 시작되면 `/handoff` 뒤 `/clear`를 권한다.

**큰 도구 출력** (2026-12-05, 기기 한 대, 메인 세션 기록에 [output_replay.py](../../tools/output_replay.py), 서브에이전트 기록 제외)
- 어디로 가나: 도구 결과 글자 중 Bash 44.5%, MCP 30.6%(대부분 브라우저 도구), Read 15.1%, WebSearch 4.0%.
- Claude Code는 이미 Bash 출력이 한도를 넘으면 파일에 저장하고 2KB 미리보기만 보여준다(시험: 11.9KB는 그대로, 15.4KB는 미리보기. 문서화된 `BASH_MAX_OUTPUT_LENGTH`로 낮출 수 있다: 6000이면 6.4KB가 미리보기). 그래서 모든 Bash 명령을 감싸지는 않고 평범한 테스트·빌드 명령(아래)과 범위를 정하지 않은 git·컨테이너 로그([13](13-install.md))만 감싸며, `--lean`이 `bashOutputMaxChars: 15000`을 둔다.
- 새는 곳은 그 파일이나 큰 파일을 통째로 다시 읽는 것이다. 읽기 가드 훅은 offset·limit 없이 20KB가 넘는 Read를 막고 검색 뒤 범위 읽기를 요구한다. 로그, lock 파일, 압축·생성 파일, `node_modules`·`dist`·`build`·`.next` 안의 파일은 8KB부터 막는다. 1MB가 넘으면 통째로 읽지 말고 서브에이전트에 검색을 맡기라고 한다. 소스가 아닌 12KB 초과 파일 중 대부분이 끊기지 않는 200자 이상 덩어리인 것(한 줄 base64, hex 덤프, 압축된 번들)도 막는다. limit을 주면 일부러 읽을 수 있다. `head_limit` 없는 Grep 내용 출력은 100줄로 자른다. Claude Code가 이미 Glob을 경로 100개에서 끊으므로, 가드는 `node_modules`·빌드 출력·가상 환경이 있는 폴더에서 전부 맞는 Glob(`**/*` 등)만 거절한다. 재생 추정(20KB 기준만 있던 때): 도구 결과 글자의 7.3%(근사치: 훅은 파일 바이트, 재생은 결과 글자를 센다). 작은 시험(95KB 로그에서 오류 줄 하나 찾기, haiku, 사용자 설정 끔)에서 가드가 있으면 150k와 194k 토큰, 없으면 191k와 262k였고 모두 그 줄을 찾았다. 각 2회.
- 테스트·빌드·린트·타입 검사 출력은 자르기 훅이 줄인다(npm·pnpm·yarn, vitest, jest, pytest, unittest, mypy, ruff, tsc, eslint, go, cargo, dotnet, msbuild, maven, gradle 등. 긴 `git log`, `git diff`, `git show`, `docker logs`, `docker compose logs`도). 성공은 마지막 몇 줄, 실패는 핵심 오류 줄과 끝부분, 그리고 전체 로그 경로를 남긴다. 적용 조건은 [13](13-install.md).
- 웹 페이지: `web-reader` 에이전트(sonnet. 웹 수집에서 haiku는 빈손이었다, [12](12-model-selection.md))가 출처와 함께 10줄 이내로 답만 돌려준다. 이 데스크톱 앱은 이미 페이지를 별도 에이전트에서 읽어서 여기서는 2.4%만 줄인다. WebFetch가 메인 컨텍스트에서 도는 CLI 세션이라면 효과가 크다(같은 재생에서 서브에이전트 포함 WebFetch가 전체 도구 출력의 23%).

| 설정 ([`--lean`](13-install.md)이 추가) | 포기하는 것 |
|---|---|
| `autoCompactWindow: 150000` | 오래된 세부가 더 일찍 요약된다 |
| `disableBundledSkills` | `/code-review`, `/simplify`, `/loop`, `/schedule` 등 내장 스킬 |
| `syncClaudeAiSkills`, `syncClaudeAiPlugins: false` | claude.ai에서 동기화된 스킬과 플러그인(먼저 `~/.claude/skills/synced`를 백업. 폴더가 지워진다) |
| `disableWorkflows`, `enableArtifact: false` | Workflows와 Artifacts |
| `includeGitInstructions: false` | 내장 커밋·PR 안내 |
| `awaySummaryEnabled`, `autoDreamEnabled: false` | 세션 요약과 백그라운드 메모리 정리(`autoDreamEnabled`는 설정 문서에 없어 아무 효과가 없을 수 있다) |
| `outputStyle: "Concise"` | 요청하지 않은 긴 설명 |
| `bashOutputMaxChars`, `MAX_MCP_OUTPUT_TOKENS`, `CLAUDE_CODE_FILE_READ_MAX_OUTPUT_TOKENS` | 큰 출력이 나뉘어 온다 |
| `CLAUDE_CODE_SUBAGENT_MODEL: haiku` | 자기 모델이 없는 서브에이전트의 품질이 낮아질 수 있다 |

모델별 `modelSettings.<model>.autoCompactWindow`(데스크톱 앱이 `"auto"`를 쓸 수 있다. 1M 컨텍스트 모델은 약 400K)가 최상위 값보다 우선한다. `python3 install.py --check`가 목록을 보여 준다.

위 측정은 이 설정을 직접 적용해서 얻었다. 설치기로 설치한 상태에서 토큰을 다시 재지는 않았다.

데스크톱 앱 설정에서 프롬프트 제안도 끌 수 있다.

**검토했지만 적용 안 함**
- 전역 effort를 낮추거나 Haiku를 기본 모델로: 지켜보지 않는 프로젝트 실행까지 바뀔 수 있다.
- rtk 같은 명령 재작성 프록시: 프로젝트 가드 훅, allow 목록과 부딪힐 수 있다.
- claude.ai 커넥터 끄기: 시작 절약이 거의 없고(5토큰 측정) 커넥터를 잃는다.
- 자동 메모리 끄기: 저장된 프로젝트 메모를 더 읽지 않는다.
- [claude-token-efficient](https://github.com/drona23/claude-token-efficient) 통째로 복사: 자체 벤치마크가 출력 4~12% 감소라서, 관련 아이디어만 `CLAUDE.md`에 넣었다.
- [ccusage](https://github.com/ryoppippi/ccusage): 절약이 아니라 측정용이고 Node가 필요하다. 대신 `token_report.py`를 썼다.
- [headroom](https://github.com/headroomlabs-ai/headroom) 같은 도구 출력 압축기: 믿어야 할 프록시나 추가 런타임. 대신 내장 출력 상한을 쓴다.
- 메모리·코드 그래프 도구([claude-mem](https://github.com/thedotmack/claude-mem), [codegraph](https://github.com/colbymchenry/codegraph), [graphify](https://github.com/Graphify-Labs/graphify)): Node, 데몬, 네이티브 바이너리가 필요하다. codegraph 자체 실행은 답변당 토큰이 62% 적지만 창에 남는 검색 컨텍스트가 약 80% 많았다. 이런 도구는 몇 턴 뒤 `/context`로 판단한다.
- [context7](https://github.com/upstash/context7), [claude-code-router](https://github.com/musistudio/claude-code-router): 키가 필요한 외부 서비스, 또는 API 키를 쥔 로컬 프록시. 첫째 필요는 "API를 추측하지 않는다" 규칙이 덮는다.
- 확인을 돌릴 때까지 턴 종료를 막는 Stop 훅([gstack](https://github.com/garrytan/gstack)은 66세션 중 42세션이 훅이 끼어든 뒤에야 리뷰어를 돌렸다고 보고): 대화 기록으로 "확인했나"를 판단하기는 틀리기 쉬워서, 설치기 버전은 더 순하고 선택 사항이다(`--stop-gate`, [13](13-install.md)).
- 코드 인텔리전스(LSP) 플러그인: 별도 언어 서버가 필요하고 효과는 확인하지 않았다.

**습관**
- 새 주제는 새 세션(`/clear`). 긴 세션에서는 `/compact`.
- 조사, 이정표, 막다른 길 뒤에 압축한다. 변경 도중에는 하지 않는다.
- 자동 압축을 기다리지 말고 `/compact`에 초점을 준다(`/compact keep the auth change, drop the test debugging`).
- 시도가 실패하면 수정 위에 지적을 쌓지 말고 `/rewind`(Esc 두 번)로 그 전으로 돌아가 배운 것으로 다시 묻는다.
- 도구 출력이 다시 필요한지, 결론만 필요한지 묻는다. 후자라면 서브에이전트가 읽은 내용을 내 컨텍스트 밖에 둔다.
- 파일과 원하는 결과를 명시하고, 큰 일은 먼저 계획한다.
- 화면 조작 작업은 짧게, 가끔 `/context`와 `/usage`를 본다.
- 간단한 일에는 가벼운 모델과 낮은 effort를 고르고, fast mode는 끈다. 작업 크기별 구성은 [12](12-model-selection.md).
- 서브에이전트와 병렬 세션은 필요할 때만 쓴다.
- 그 세션에서 쓰지 않는 커넥터는 끈다. `/context`에서 MCP 도구 정의를 확인한다. [task-master](https://github.com/eyaltoledano/claude-task-master)는 도구 36개 전부가 약 21,000토큰, 핵심 7개는 약 5,000토큰이라고 보고한다. 지금은 도구를 미뤄 불러와 작을 수 있다(위 커넥터 5토큰 측정).

**캐시** ([prompt caching](https://code.claude.com/docs/en/prompt-caching))
- 모델과 effort는 시작할 때 고른다. 모델을 바꾸면(또는 다른 `model`의 스킬·에이전트를 쓰면) 대화 전체를 캐시 없이 다시 읽는다. 오래된 모델에서는 effort 변경도 그렇다.
- 캐시는 계정과 설정에 따라 5분 또는 1시간 공백을 버틴다(`promptCacheTtl`). 긴 세션에서 오래 쉬면 기록 비용을 다시 낸다.
- `/usage`는 캐시 미스와, 최근 사용량의 10% 이상을 차지한 행동을 보여준다.
- 같은 명령이 계속 실패하면 재시도 말고 접근을 바꾼다. [token-optimizer](https://github.com/alexgreensh/token-optimizer)는 반복 실패 뒤 알려주는 훅으로 이를 하고, 설치기도 비슷한 것을 넣는다(같은 명령이 두 번, 또는 Bash가 연속 세 번 실패할 때, [13](13-install.md)).

**외부 측정** (2026-12-07에 검색·페이지 요약으로 확인, 여기서 재현하지 않음)
- [컨텍스트 파일 연구](https://arxiv.org/abs/2602.11988)는 비용이 20% 넘게 늘고 성공률은 대체로 그대로라고 보고한다. `CLAUDE.md`는 짧게.
- JetBrains가 잰 [rtk](https://blog.jetbrains.com/ai/2026/07/rtk-claude-code-token-savings/)는 낮은 effort에서 비용 +7.6%, 높은 effort에서 변화 없음.
- [관찰 마스킹](https://arxiv.org/pdf/2508.21433)은 비용을 52.7% 줄였지만, [후속 논문](https://arxiv.org/html/2611.22238)은 캐시 입력이 쌀 때 오히려 비싸진다고 한다. 적용하지 않음.

**되돌리기**
1. 합치기 전에 `~/.claude/settings.json`, `CLAUDE.md`, `skills/synced`, `plugins/synced`를 백업 폴더에 복사한다.
2. 복사본에서 `settings.json`과 `CLAUDE.md`를 되돌린다. 그 뒤의 변경도 함께 되돌아간다.
3. 설치기를 썼다면 대신 `python3 install.py --uninstall`.
4. 출력 스타일과 프롬프트 제안은 데스크톱 앱 Settings → Claude Code에서 되돌린다.

## 멀티에이전트 라운드

**측정함** 라운드당 입력 토큰이 38,270에서 13,721로(약 64% 감소). 실제 전체 라운드는 측정하지 않았다. 아래 항목별 기여도 따로 재지 않았다.

**어떻게**
- `CLAUDE.md`는 짧게: "자세한 것은 docs/에, 필요할 때만 읽는다".
- 필요한 에이전트만 부르고([17](17-code-first.md)) 단계 사이에는 JSON만 넘긴다([15](15-json-handoff.md)).
- 에이전트에게 웹과 MCP를 막고, 읽는 파일을 제한하고, 출력 길이를 제한하고, 한 번만 재시도한다.
- 기다리기, 감시, 반복은 코드가 한다. 모델은 기다리거나 폴링하지 않는다.
- 무인 호출에서는 `--strict-mcp-config`와 `--tools`로 필요 없는 도구 정의를 뺀다.
- 전역 지시: [CLAUDE.md](../../setup/CLAUDE.ko.md) — 필요한 부분만 읽기, 화면은 글자 먼저, 서브에이전트는 작업 크기에 맞게, 짧은 답, 압축 지시.
- 전역 설정: [install.py](../../install.py) — 출력 상한, 기본 서브에이전트 모델(`--lean`), 테스트 출력을 자르는 훅.

**사용량 한도 관리** ([usage_gate.py](../../templates/agent-pipeline/scripts/usage_gate.py))
- `--output-format stream-json --verbose`의 `rate_limit_event`에서 사용률과 리셋 시각을 읽는다.
- 기준값(원래 0.97)에 닿으면 새 일을 시작하지 않고 마무리한다.
- 원래 프로젝트는 라운드마다 `claude -p /usage`로 확인했다(모델 토큰을 쓰지 않음).

**한계** 이벤트 형식은 문서화된 약속이 아닐 수 있다. 바뀌면 조용히 읽기에 실패한다. 원래 프로젝트는 읽지 못하면 그냥 계속한다(fail-open).
