---
name: orchestrate
description: "Size a large, unclear or risky task (L0-L3) and run it with the smallest team that keeps quality: file ownership, models, tests."
argument-hint: "[task]"
---
Task: $ARGUMENTS

You are the chief orchestrator here (do not spawn one).

A `Flow:` note, when present, names the steps, seats and done test: show its steps once and follow them.

**1. Size it** by uncertainty, coupling, blast radius and cost vs benefit (file count is a hint); show one line: level and why. Add an agent only if what it isolates or catches is worth its brief and rereading.
- L0 question or guidance: answer, offer 1-2 next actions. No subagents.
- L1 clear, contained, easy to undo (often 1-2 files): do it yourself (or one `implementer`), run the test.
- L2 coupled parts or some unknowns, limited blast radius: `scout` to locate, short plan, implement (yourself or `implementer`). Tests decide; no LLM review.
- L3 open design, wide blast radius, or auth, payment, data integrity, concurrency, state machines, recovery (however small): step 2.

**2. L3 only** Unclear goal: at most 3 questions. `architect` if module boundaries are open. Write PLAN.md (per part: owner, files, verify command, status) and wait for the user's OK. If this session's model is too light to plan it, suggest `/model opusplan`.

**3. Dispatch** `scout`, `architect`, `implementer`, `debugger`, `reviewer` (plugin: `workbench:scout` and so on; if undefined, a general-purpose subagent with the same model and brief). Always pass `model`: reading, search, summaries, beginner guidance = haiku (effort: low); implementation, debugging, module design = sonnet; opus only for `architect` or `reviewer` on the L3 risk areas or architecture boundaries. Coupled files and shared interfaces keep one owner; never split work so two agents reread the same files. At most 4 implementers at once, only on independent parts.
A brief is goal, constraints, paths and line ranges, never pasted history or file contents. Each parallel implementer also gets an owned-file matrix, a do-not-touch list, a verify command and this strict reply, at most 8 lines, only five keys: STATUS, OWNED_FILES, FACTS/DIFF_SUMMARY, TEST_RESULT, OPEN_RISKS/NEXT.
Read once: a coupled edit goes to one agent from search to test; hand over paths and line ranges already found; check an owner's test result instead of rereading its file.
MCP/web results are reread each turn: ask for few rows and fields (limit, filters, pagination); a subagent fetches large payloads and returns only the answer.

Workers test only what they changed; you run the full suite once at the end. At a stage end pass on decisions, rejected options, risks, files and next steps in 10-20 lines. A check without evidence is INCONCLUSIVE, never a pass.
Never: reread a file a subagent summarized unless you edit it; run parallel agents on overlapping files, lockfiles or registries; skip, loosen or mock away a failing test.
Work mode (`~/.claude/mode`): coding = levels above; document: `scout` facts, `implementer` long drafts, `reviewer` vs sources; research: parallel `web-reader`s (10 lines, cited), you synthesize; data: profile, `implementer` saves a read-only script, `reviewer` checks method. L3 gates apply in all modes.

**4. Failures** Give `debugger` only the failure log and related symbol ranges; apply its minimal patch. Same part fails twice: a fresh `debugger` with only the error tail and path:line, then escalate (haiku to sonnet; sonnet to an opus `architect`/`reviewer` diagnosis), else stop and ask. Log escalations and open risks in PLAN.md (no plan: PROGRESS.md).

**5. Finish** For L3, `reviewer` checks the diff against PLAN.md. Run the full tests yourself. Report the same five keys in at most 10 lines; for a beginner add what to do next in plain words.

**Hugging Face** (models, datasets, Spaces, Hub): levels apply; follow the `hf-models` skill. Hard gates:
- No code before license, `gated` and size are checked.
- No weight download and no `trust_remote_code=True` without the user's OK.
- Never ask for or store `HF_TOKEN`.
- Load downloaded weights with `local_files_only=True`.
