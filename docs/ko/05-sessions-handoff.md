# 05. 세션: 이어가기, 갈라치기, 인계

**무엇** 다시 설명하지 않고 일을 이어가고, 원래 것을 잃지 않고 다른 방법을 시도하고, 짧은 파일로 새 세션에 일을 넘긴다.

**왜** 긴 세션은 느리고 비싸며, 오래된 부분일수록 잘 쓰이지 않는다([20](20-evidence.md)). 좋은 인계 노트를 가진 새 세션이 여러 턴 지난 같은 세션보다 나은 경우가 많다.

**어떻게** ([sessions](https://code.claude.com/docs/en/sessions))
| 필요 | 명령 |
|---|---|
| 이 폴더의 마지막 세션 이어가기 | `claude --continue` (`-c`) |
| 목록에서, 또는 이름·id로 고르기 | `claude --resume`, `claude --resume auth-refactor`. 세션 안에서는 `/resume` |
| 찾기 쉽게 세션 이름 붙이기 | `claude -n auth-refactor`, `/rename auth-refactor` |
| 원래 것을 두고 다른 방법 시도 | `claude --continue --fork-session`. 세션 안에서는 `/branch try-streaming` |
| 풀 리퀘스트 뒤의 세션으로 돌아가기 | `claude --from-pr 123` |

- `claude -p` 실행은 목록에도 `--continue`에도 나오지 않는다.
- 대화 기록은 기본 30일 동안 `~/.claude/projects/<project>/<session-id>.jsonl`에 남는다(`cleanupPeriodDays`). 이 저장소의 토큰 보고, 가드 재생, 평가 후보 수집이 이것을 읽는다([10](10-token-saving.md), [13](13-install.md)).

**파일로 인계** 세션이 길어지거나 주제가 바뀌면 인계 노트를 부탁하고 새로 시작한다:
```text
SESSION_NOTES.md를 써: 요청과 제약, 내린 결정, 바꾼 파일,
어떻게 검증했는지, 검증 안 한 것, 다음 단계를 순서대로.
```
새 세션에서: `SESSION_NOTES.md 읽고 다음 단계 진행해.` 이 저장소가 그렇게 관리된다([SESSION_NOTES.md](../maintainers/SESSION_NOTES.md)). [templates/basic](../../templates/basic)의 `/handoff` 스킬이 같은 일을 한다. 설치기의 compact 훅은 압축 뒤 프로젝트 루트의 `SESSION_NOTES.md`, `PLAN.md`, `PROGRESS.md` 끝부분을 다시 넣어 주므로, 한 세션 안에서도 같은 파일이 살아남는다([09](09-memory.md)).

`SESSION_NOTES.md`를 편집 도구로 덮어쓰면 이전 판이 `.claude/session-notes/`에 날짜별로 남는다. `python3 setup/hooks/workbench_notes.py search 낱말`로 찾는다.

**좋은 노트** 대화 기록이 아니라 이유가 붙은 결정. 확인한 것은 정확한 명령과 결과. 명시적인 "검증 안 함" 목록. 처음 보는 사람도 시작할 수 있는 다음 단계. 비밀 없음: 커밋된다.

**한계** 노트는 세션이 알던 만큼만 좋다. 틀린 결론도 같이 넘어간다. 노트는 짧게 쓰고 일이 끝나면 지운다.
