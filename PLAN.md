# PLAN: workbench v5.0 (branch control-upgrade) — 승인 대기

규칙: stdlib만, 안전 훅 약화 없음, push/release 없음. `templates/basic/.claude`에서 고치고 `sync_copies.py --apply --prune`. 이전 계획(v4.0)은 git 기록에 있음.

## 조사 결과: 앱 Plugins 탭에 꺼지지 않는 이유 (2026-12-21, 읽기 전용)
- CLI: `~/.claude/settings.json` `enabledPlugins`의 `@synced` 4개는 `false`, `claude plugin list`도 꺼짐. 로컬 쓰기는 성공.
- 데스크톱 앱 데이터: `%LOCALAPPDATA%\Claude-Data\claude_pzs8sxrjxfjjc\`
  - `rpm\…\manifest.json`: 계정에서 받은 플러그인 4개(`installedBy: user`).
  - `plugin-list\…\plugins.json`: 같은 4개가 `enabled: true`.
- 결론: 앱 UI 목록은 claude.ai 계정 상태이고 CLI 설정을 반영하지 않음.
- 미확인: `plugin-list`를 손으로 고치면 앱이 덮어쓰는지(추정). 앱 재시작 뒤 사용자 확인이 필요.
- `~/.claude.json` mcpServers는 비어 있음.

## 처리 방침
- 앱 내부 파일은 **쓰지 않음**(비공개 형식, 서버가 원본).
- `verify`는 `@synced`를 "로컬 비활성 완료 · 앱 화면은 claude.ai 계정 항목이라 앱/웹에서 해제 필요"로 표시하고 `manual_only`에 넣음. 앱 manifest는 읽기만.
- 로컬에서 끌 수 있는 것(user 플러그인, user MCP, 스킬)은 지금처럼 실제 적용.
- 추천 4개 미만이면 web-reader로 보충. 그래도 관련 있는 것이 모자라면 채우지 않고 그대로 알림.

## 단계와 담당 파일 (단계마다 테스트)
| # | 내용 | 파일 | 담당 |
|---|---|---|---|
| 1 | 정직한 상태 표시, 꺼진 플러그인을 고르면 enable, Default 때 `active-task.json` 삭제, Design을 모드 목록·PROTECTED·AGENT_POLICY에 추가 | `mode-default/mode_backup.py`, `catalog*`, `test_mode_layers.py` | sonnet |
| 2 | 추천 엔진: 하위 작업 단위 매칭, notion·trade-study 제거, `노션` 분류, Design 8분류, PICK.md 2·4·5단계 | `mode-pick/*`, `test_mode_pick.py`, `test_tool_matcher.py` | sonnet |
| 3 | `design`·`디자인` 스킬, `design_lint.py`, `기본` 정합, undo 문구 삭제 | `skills/{design,디자인,기본,mode-default,mode-reset}` | sonnet |
| 4 | 훅·설치·doctor 연결 | `setup/hooks/*`, `install.py`, `tools/doctor.py` | sonnet |
| 5 | 6번째 버튼 Design (#ec4899) | `mods/workbench-modebar/*` | sonnet |
| 6 | Windows 시간 테스트, `.gitignore` `.env` | `test_fast_check.py`, `.gitignore` | 직접 |
| 7 | 전체 검증, reviewer(opus), 설치본 동기화, 커밋 | CHANGELOG, `~/.claude` | 직접 |

## 주의
- 전체 테스트는 `WORKBENCH_CLAUDE_BIN=none-such`로 실행(실제 플러그인 보호).
- 설치본 동기화 전 `~/.claude/backups/v50-20261221/` 백업.
- 커밋에는 아직 커밋 안 된 이전 Default 수정도 들어감.
- 완료 기준: unittest 0 실패, modebar 테스트, `sync_copies --check`, `check_docs`, doctor 0 FAIL/0 WARN.
- 새 버튼·앱 화면의 실제 표시는 새 세션에서 사용자 확인이 필요.

## 부록: 사용자 지시서 v5.0 요구사항 (원문 대화는 /clear 뒤 없음)
"우회 금지, 무관한 하드코딩 도구 금지, 전부 검증 전 완료 보고 금지."

### A. 켜기/끄기
- 플러그인·MCP를 앱이 읽는 설정에서 실제로 끄고 켜기, 무손실 백업·복원. 서버 항목은 파일·로그로 증명하고 `로컬 비활성 완료` / `claude.ai 서버 동기화 항목 — 앱/웹에서 1클릭 해제 필요` 표시, verify에서 꺼짐으로 거짓 보고 금지.
- `plan_core()`: 추가 설치 루프의 `pid in state: continue` 때문에 6단계에서 고른 "설치됨·꺼짐" 플러그인이 빠짐 → 항상 `auto_enable`(`action: "enable"`).
- `reset_to_default()`: `workbench-state/active-task.json` 삭제.

### B. 추천 엔진 (taxonomy.json, trusted_registry.json, tool_matcher.py, PICK.md)
- notion은 사용자가 `노션`을 고른 경우만. document에 `노션 (Notion)` 분류 추가. 일반 문서 분류에서 trade-study-report 등 제조·공학 스킬 제거.
- 분류 + 하위 작업 단위로 4종(플러그인, MCP, 외부 스킬, 로컬 스킬) 매칭. coding/document/data/research/design 모든 분류를 채움(예: 기획+발표 → pptx·docx·pdf 작성, Mermaid/로드맵, doc_lint.py).
- PICK 4단계: 관련 후보 합계 4개 이상. 모자라면 web-reader(haiku, 10줄 이내, `MB cache-get/cache-put` 7일)로 공식 또는 인기(GitHub 저장소+별 수) 항목 보충.
- PICK 5단계: 항목마다 [플러그인/MCP/외부스킬/로컬스킬], [공식 인증/비공식·인기/로컬], 쉬운 한국어 1–2줄, 고른 하위 작업에 맞는 이유, [로그인 필요/바로 사용 가능].
- PICK 2단계: `감지된 언어: 한국어 — 이 언어로 진행할까요?`. coding은 `detect` 결과를 보여 주고 AskUserQuestion으로 그대로/바꾸기/추가 확인("without asking" 삭제). 빈 프로젝트는 스택 1개와 한 줄 이유 후 확인.

### C. 감사 버그
- `skills/기본/SKILL.md`: `name: 기본` 추가, mode-default SKILL과 동일(verify + PICK 7·8단계).
- `(undoable)`, `undoably`, `with undo` 삭제: mode-default, 기본, mode-reset SKILL.md, install.py.
- `test_fast_check.py`: `fast.check(path)` 프로세스 안 `<0.5s`, subprocess 1회 Windows `<3.0s` / POSIX `<1.0s`.
- `.gitignore`: `.env`, `.env.*`, `!.env.example`.

### D. Design 모드
- `WORK_MODES`에 `design` 추가. 모드바 6번째 버튼 `Design`: 14–16px 인라인 SVG(팔레트/펜촉), 로즈핑크 `#ec4899` 글로우, 누르면 낙관적 강조·실패 시 되돌림, `/design` 실행. `~/.claude/mods/workbench-modebar/`에도 동기화.
- statusline PILLS: `("design", "Design", "236;72;153", "✦")`.
- `skills/design`, `skills/디자인`, stdlib `skills/design/design_lint.py`(SVG 문법·viewBox, CSS·토큰 JSON 유효성, 기본 접근성). 명령 경로는 `skills/mode-default/`.
- registry: frontend-design, figma, playwright, SVG·UI·모션·디자인시스템 스킬 + web-reader 보충.
- 연결: workbench_modes, workbench_session(EN/KO 바이트 예산 내), workbench_router, mode_backup(PROTECTED, AGENT_POLICY), catalog.json, catalog_render, install(MODES), doctor.
- taxonomy 8분류(KO/EN, 하위 34자 이하, 쉼표 없음):
  - 웹·UI/UX 디자인 (Web & UI/UX Design): 랜딩 페이지 시안 / 대시보드·어드민 UI / 모바일 앱 화면 흐름 / 반응형·다크모드·접근성 / UX 감사 및 리디자인
  - 모션·인터랙션 디자인 (Motion & Interaction): 웹 마이크로인터랙션(CSS·GSAP·Framer) / Lottie·SVG 모션 그래픽 / 화면 전환·스크롤 애니메이션 / 모션 이징·타이밍 가이드 / 영상·타이포 모션 시퀀스
  - 포스터·인쇄·편집 (Poster & Print Design): 행사·공연·전시 포스터 / 브로슈어·리플렛·카탈로그 / 명함·패키지·라벨·굿즈 / 인쇄 타이포·그리드·여백 / CMYK·도련·인쇄용 PDF 검수
  - 브랜드·로고·아이덴티티 (Brand & Identity): 로고·워드마크·SVG 심볼 / 브랜드 컬러·타이포 시스템 / 브랜드 가이드·무드보드 / 리브랜딩·비주얼 톤앤매너 / 브랜드 에셋 키트 정리
  - SNS·마케팅 비주얼 (SNS & Marketing Visuals): 인스타 카드뉴스·캐러셀·스토리 / 유튜브 썸네일·채널 아트 / 광고·히어로 배너 다중 규격 / 이벤트·프로모션 그래픽 / 이커머스 상세페이지 비주얼
  - 디자인 시스템·토큰 (Design System & Tokens): 디자인 토큰(색상·간격·타입) / 재사용 UI 컴포넌트 라이브러리 / Figma-코드(Tailwind·React) 동기화 / 아이콘·스타일 가이드 문서화 / 멀티 테마 토큰 구조화
  - 3D·일러스트·아이콘 (3D & Illustration): 커스텀 SVG 아이콘·심볼 세트 / 웹 3D(Three.js·Spline) 비주얼 / 일러스트·에디토리얼 아트워크 / 인포그래픽·다이어그램 시각화 / 제품 목업·연출 비주얼
  - 프로토타입·피그마 협업 (Prototyping & Handoff): Figma 시안-프론트엔드 코드 변환 / 인터랙티브 클릭 프로토타입 / 디자인 QA·픽셀 비교 검수 / 개발자 핸드오프 스펙 정리 / 디자인 리뷰 체크리스트

### E. 검증·마무리
- `sync_copies.py --apply --prune`; 백업 후 `~/.claude/skills/`, modebar 설치본 동기화.
- 테스트: 플러그인·MCP·스킬 끄기/켜기, 꺼진 플러그인 재활성, active-task 삭제, document(기획+발표)에 notion·trade-study 없음·후보 4개 이상·web-reader 보충 계약, 버튼 6개·Design 아이콘/글로우·8분류, test_fast_check.
- 게이트(PYTHONUTF8=1): unittest 100%, modebar.test.tsx, `sync_copies --check`, check_docs, doctor 0 FAIL 0 WARN.
- `control-upgrade`에 로컬 커밋(push 금지). 5개 키 보고 + 앱 UI가 플러그인 상태를 읽는 방식의 정확한 조사 결과 포함.
