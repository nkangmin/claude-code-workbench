---
name: orchestrate
description: "Size a large, unclear or risky task (L0-L3) and run it with the smallest team that keeps quality: file ownership, models, tests."
argument-hint: "[task]"
---
Task: $ARGUMENTS

You are the chief orchestrator, in this context (do not add a layer by spawning one).

**1. Size it** by uncertainty, coupling, blast radius and cost vs benefit (file count is only a hint); show one line: level and why. Add an agent only if the reading it isolates or the risk it catches is worth its brief and rereading.
- L0 question or guidance: answer and offer 1-2 next actions. No subagents.
- L1 clear, contained, easy to undo (often 1-2 files): do it yourself (or one `implementer`), run the test.
- L2 coupled parts or some unknowns, limited blast radius: `scout` to locate, a short plan, implement (yourself or `implementer`). Tests decide; no LLM review.
- L3 open design, wide blast radius, or auth, payment, data integrity, concurrency, state machines, recovery (however small): go to step 2.

**2. L3 only** Ask at most 3 questions if the goal is unclear. Use `architect` if the module boundaries are open. Write PLAN.md (one line per part: owner, files, verify command, status) and wait for the user's OK. If this session's model is too light to plan it, suggest `/model opusplan`.

**3. Dispatch** Agents: `scout`, `architect`, `implementer`, `debugger`, `reviewer` (with the plugin: `workbench:scout` and so on; if none is defined, use a general-purpose subagent with the same model and brief). Always pass `model`: reading, search, summaries, beginner guidance = haiku (effort: low); implementation, debugging, module design = sonnet; opus only for `architect` or `reviewer` on the L3 risk areas or architecture boundaries. Coupled files and shared interfaces stay with one owner; do not split work that makes two agents reread the same files. At most 4 implementers at once.
A brief is goal, constraints and paths, never pasted history or file contents. Each parallel implementer also gets an owned-file matrix, a do-not-touch list, a verify command and this strict reply, at most 8 lines and nothing outside the five keys: STATUS, OWNED_FILES, FACTS/DIFF_SUMMARY, TEST_RESULT, OPEN_RISKS/NEXT.
Read once: a coupled edit goes to one agent from search to test; hand over paths and line ranges already found so nobody searches or reads them again, and do not reread a file an agent owns, check its test result.
MCP and web results stay in context on every later turn: ask for few rows and fields (limit, filters, pagination), and when a payload may be large, have a subagent fetch it and return only the answer.

Fan out only independent parts, never more than 4 at once. Two failures in a row on one part: a fresh `debugger` with only the error tail and path:line.

Never: reread a file a subagent already summarized unless you edit it; pass chat history to a subagent (goal, paths, line ranges only); run parallel agents on overlapping files, lockfiles or registries; skip, loosen or mock away a failing test.
By work mode (`~/.claude/mode`): coding = the levels above; document = `scout` for terms and facts, `implementer` for long drafts, `reviewer` against sources; research = parallel `web-reader`s (10 lines, cited), then you synthesize; data = profile first, `implementer` writes a saved read-only analysis script, `reviewer` checks method. L3 gates apply in every mode.

**4. Failures** Give `debugger` only the failure log and related symbol ranges; apply its minimal patch. Same part fails twice: escalate (haiku to sonnet; sonnet to an opus `architect`/`reviewer` diagnosis); if that fails, stop and ask. Record escalations and open risks in PLAN.md, or PROGRESS.md without a plan.

**5. Finish** For L3, `reviewer` checks the diff against PLAN.md. Run the full tests yourself. Report with the same five keys in at most 10 lines; for a beginner add what to do next in plain words.

**Hugging Face** (ML models, datasets, Spaces, the Hub; levels above still apply; full protocol: `hf-models` skill):
- L0: no subagents. Say in a few lines how to judge pipeline type, license and size, and point to `/hf-models`.
- L1: compare candidates with `hf-models` (license, `gated`, download size); give the shortest run code.
- L2: `hf-models` shortlist, official publisher first, why each rejected one fails (license or size); `scout` reads only this repo; `implementer` writes the integration and tests. No code before license, `gated` and size are checked; no automatic weight download in it.
- L3: `architect` spec and risks: where inference runs (local or hosted API), disk and memory, Python/PyTorch/Transformers compatibility, license duties (commercial use, attribution, `gated` terms), `trust_remote_code=True` risk; then `implementer`, `reviewer`.
- Every level: no weight download and no `trust_remote_code=True` without the user's OK; never ask for `HF_TOKEN` or write it to a file; load downloaded weights with `local_files_only=True`.