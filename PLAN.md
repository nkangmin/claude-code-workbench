# PLAN: workbench upgrade (branch control-upgrade)

Rules: stdlib only, no feature loss, no weakened safety checks, no push/release. Edit agents/skills in `templates/basic/.claude`, then `sync_copies.py --apply`. One local commit per phase after tests pass. Eval measurement (`eval_run.py --no-plan-gate`, 14 tasks) once at the end.
Gate per phase: `PYTHONUTF8=1 python -m unittest discover -s tests`, `tools/check_docs.py`, `tools/sync_copies.py --check`.

## Audit so far
- `playbook` text remains only in `install.py` (OLD migration, intentional). No orphan `playbook_*.py` in `setup/hooks/`. Phase 1 is mostly a check.
- `workbench_modes.py` does not exist. Always-on prefix now: CLAUDE.en 1793 B, CLAUDE.ko 1920 B, workbench_session.py 12257 B, agents 11.7 KB (chief-orchestrator 5082 B).
- Known bug: read guard answers "already requested" for never-read files (blocks Read). Fix first.

## Phases (files / done when)
1. **Hygiene** (install.py, hooks.json, tests): grep audit, hooks.json points only to workbench_*; baseline green. Commit only if something changes.
2. **Tokens**
   - 2.1 `workbench_read_guard.py` (+ new tests/test_read_guard_index.py): fix false "already requested"; inline index <=450 chars (code/md/data, secrets masked); subsumed-range warn once; Grep head_limit; per-mode thresholds.
   - 2.2 `workbench_trim_tests.py`: ANSI strip, repeated-frame dedup, extra runners, full log kept in temp path; no new permission paths.
   - 2.3 chief-orchestrator.md / orchestrate SKILL / CLAUDE.{en,ko}.md / workbench_session.py / descriptions: dedupe, keep every rule and HF gate (test_sync asserts them). Byte-budget regression test.
   - 2.4 `workbench_context.py`, `workbench_router.py`: compact `[CTX ...]` / `[ROUTE ...]` directives, 0 bytes on clean L0/L1, systemMessage kept for coach.
3. **Modes**: new `setup/hooks/workbench_modes.py` (SSOT dict) used by mode_backup.py, catalog_render.py, session, router, install.py; parity test vs catalog.json. `workbench_stop.py` gates for document / research / data (blocks once per turn). Mode skills + session blocks completed. Register new file in install.py.
4. **Orchestration**
   - 4.1 router task sizer + dispatch spec from workbench_math.
   - 4.2 Trigger C in orchestrate_guard / edit_guard (same 3 exits; never blocks 1-2 file L1); ownership via PLAN.md parser / `.claude/edit-scope.json`.
   - 4.3 agent frontmatter right-sizing (web-reader haiku, maxTurns etc.), 5-key contract kept.
   - 4.4 `workbench_nudge.py` escalation packet.
5. **Observability/tests**: diagnose.py metrics (no raw text/paths), offline eval scenarios for document/research/data, tests for every changed hook.
6. **Final**: sync, all gates, bench_dispatch --runs 10, doctor.py, one eval measurement, 5-key report + before/after table.

## Risks
- Phase 2.3 and 3 touch the L3 rule in 3 places (CLAUDE.en/ko, CORE); change together.
- Phase 4 changes hook blocking behaviour: each change needs a "still blocks" and "does not block L1" test.
- Whole suite takes ~280 s on the Drive folder; run it once per phase, targeted tests in between.
- Eval -20% is a target to measure, not a promise; I will report the actual number.
