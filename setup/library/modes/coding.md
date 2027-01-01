# Coding recipes

## bugfix
Goal: the reported failure is gone, its cause is fixed once, and a test would catch it next time.
1. Reproduce with one command and keep its key lines. No reproduction: say so, then work from evidence, not from a guess.
2. List 2-3 possible causes and, for each, what would prove it wrong. Test the cheapest first. A cause the user named is a guess too. Causes in separate parts of the system: one `debugger` each, in parallel, at most 3.
3. Grep every caller of the function you will touch. Fix the shared root, not each symptom.
4. Write the failing test, watch it fail, fix, watch it pass with the same command as step 1.
5. Run `diff_audit.py`, then the nearest test file, then the full suite once.
Two fixes that share one assumption failed: write the assumption down and test it directly before a third.
Deeper: superpowers:systematic-debugging, pstack:principle-fix-root-causes, pstack:principle-attack-the-premise, mattpocock:diagnosing-bugs, compound:ce-debug, knowledge-work:debug, knowledge-work:incident-response.

## feature
Goal: the smallest complete change that meets a stated contract.
1. Write the contract: inputs, outputs, errors, one example each. Unknowns that change the design: ask, at most 3.
2. Climb the ladder and stop at the first step that fully works: not needed, already in this codebase, standard library, installed dependency, one line, minimum new code.
3. Name the data shape before the logic. Make wrong states impossible where the language allows it.
4. Build in slices that each end in a check. Test first for branches, parsing, money, security and concurrency.
5. Cover callers, fixtures, config and docs the change breaks. Leave unrelated code alone.
Deeper: ponytail:ponytail, superpowers:test-driven-development, addyosmani:incremental-implementation, anthropic-plugins:feature-dev, pstack:architect, ecc:orch-pipeline, wshobson:team-composition-patterns, knowledge-work:testing-strategy
Screen work in code: impeccable:harden for empty, error and long-text states, impeccable:audit for accessibility.

## refactor
Goal: same behavior, less to read.
1. Freeze behavior: run the tests, or record example outputs for the paths without tests.
2. Order: delete, inline, rename, move, then extract. Keep error handling and validation when merging code.
3. One kind of change per step, tests after each. A bug found on the way is a separate change.
4. Move every caller, then delete the old path in the same change. No leftover compatibility layer.
5. Report lines before and after, and the test result before and after.
Deeper: ponytail:ponytail-audit, caveman:safe-refactor, compound:ce-simplify-code, anthropic-plugins:code-simplifier, mattpocock:improve-codebase-architecture, knowledge-work:tech-debt.

## review
Goal: real defects with a way to trigger each, nothing invented.
1. Read the spec and the diff, not the author's summary.
2. Pick only the lenses the change can break. API: security, performance, structure. Screen: structure, tests, accessibility. Migration: performance, data safety (a way back, row counts). Login or permissions: security, tests. One reviewer; more only for separate high-risk lenses.
3. Each finding: `path:line`, the input that breaks it, the effect, the fix. Cannot name the input: mark it a question.
4. Severity = damage x likelihood. Critical: data loss, break-in, outage. High: a main function broken, or any hole an outsider can reach. Medium: partial, or has a way around. Low: cosmetic.
5. Several reviewers: same place and problem is one finding with the higher severity; same place, different problem stays two; opposite advice is shown with both reasons.
6. Check findings against the code before reporting. No findings is a valid result.
Deeper: anthropic-plugins:code-reviewer, anthropic-plugins:silent-failure-hunter, anthropic-plugins:pr-test-analyzer, addyosmani:code-review-and-quality, pstack:interrogate., wshobson:multi-reviewer-patterns, knowledge-work:code-review, anthropic-plugins:code-review

## security
Goal: an attacker-controlled input is traced from entry to effect.
1. List entry points, trust boundaries and secrets. Read-only until the user approves a fix.
2. Follow each input to the sink. Report only paths that are reachable, with the request that reaches them.
3. Fix at the boundary, add a test that sends the bad input, and check the sibling endpoints for the same hole.
Deeper: security-audit:SKILL, security-audit:ATTACK-CLASSES, addyosmani:security-and-hardening.

## performance
Goal: one named number improves and you can say why.
1. Fix the workload, the metric and the machine. Measure at least 3 runs before any change.
2. Find what limits the number (profile). Change one thing. Measure the same way.
3. Keep it only if the gain is larger than the spread between runs. Check that correctness tests still pass.
Deeper: addyosmani:performance-optimization, pstack:benchmark-checklist, pstack:principle-explain-the-number, compound:ce-optimize.

## plan
Goal: a plan someone else could carry out without asking.
1. Goal, done test (number or yes/no), constraints, and what stays out of scope.
2. Compare two designs in a few lines when the choice is hard to reverse. Name the cost of each.
3. Parts: owner, files, verify command, depends on. No file in two parallel parts.
4. Order parts so each ends in a check. Put the riskiest unknown first as a throwaway prototype.
Deeper: superpowers:writing-plans, spec-kit:plan-template, openspec:proposal, mattpocock:to-tickets, pstack:blast-radius, omc:agent-topology, knowledge-work:architecture, knowledge-work:system-design

## team
Goal: each agent earns its cost, or one agent does it.
1. Start from one agent. Add another only for a gain you can name: work that truly runs in parallel, heavy reading kept out of the main context, a reviewer who did not make it, or a different source. Two agents reading the same input are one agent.
2. First move. Defect: make it fail. New behavior: the thinnest slice that works end to end. Changed behavior: change its test with it. Migration: convert one part fully, then at most 2 makers on separate files.
3. Shape. Each step needs the last: chain. Separate parts of one input: fan out, then merge. Input decides who fits: call only that expert. Quality has a clear test: maker and checker, at most 3 rounds. Work appears as you go: one lead hands it out.
4. Claims that must be true: up to 3 checkers with different lenses; keep a claim only when most confirm it. Unsure is not a yes. Unknown number of problems: repeat until a full round finds nothing new, within a set limit.
5. Always add a reviewer for login, permissions, user input, queries, file paths, outside APIs or secrets. Never drop a handoff that exists for safety or approval.
6. Workers test only what they changed. The full run happens once, at the end.
7. Each phase ends with 5 lines for the next agent: decided, rejected and why, risks, files, left to do.
8. Compact after research, a saved plan, a closed bug or a failed approach, never mid-edit. Save the state to a file first.
Report what failed, was skipped or was dropped, with counts. A failed worker is not "nothing found".
Team already slow: list what each handoff cost and gained, then keep it, cut named handoffs, or go solo.
Deeper: harness:team-patterns, omc:agent-topology, ecc:orch-pipeline, ecc:strategic-compact, wshobson:team-composition-patterns

## verify
Goal: evidence from the running thing, not "it should work".
1. List each thing asked and the command or screen that shows it. Nothing asked is missing, nothing extra was added. Each requirement gets PASS, FAIL or UNPROVEN. UNPROVEN: no evidence, evidence older than the last change, or a check that does not cover it. Never report it as passed.
2. For a fix: show the failure before and the pass after, same command, same input.
3. Use it three ways: normal input, wrong input, the same action twice or interrupted. Never on real data, payments or messages.
4. Feed it something that must be rejected. If that passes, the check is broken.
5. `diff_audit.py` must show no weakened test, swallowed error or stray debug line.
6. Important result: give a fresh `reviewer` only the diff and the done test, not your reasoning.
Report: works, does not work, or partly works, then the commands and results, then what was not run.
Deeper: superpowers:verification-before-completion, pstack:principle-prove-it-works, pstack:create-verification-skill, anthropic-skills:webapp-testing, omc:verify, knowledge-work:deploy-checklist, anthropic-plugins:commit, anthropic-plugins:commit-push-pr, anthropic-plugins:clean_gone
A PR only when asked: branch, tests, PR, a fresh review (ponytail:ponytail-review), fix, leave the merge to the user.

## simplify
Goal: fit the original intent again without losing a safeguard.
1. Reread the first request and the latest one. Write the real purpose in one sentence.
2. Keep current behavior in a test or sample output.
3. For each function, option, layer and dependency: who needs it today? No answer: candidate for deletion.
4. Delete, then change, then add. Validation, permissions, accessibility and rules the user set are never cut without asking.
5. A deletion that is hard to undo or changes meaning: number it and let the user choose.
Report lines before and after, what went, and what stayed on purpose.
Deeper: ponytail:ponytail-review, pstack:principle-subtract-before-you-add, pstack:principle-minimize-reader-load, karpathy:karpathy-guidelines.
Deferred limits: list the `shortcut:` comments (ponytail:ponytail-debt).

## prevent
Goal: the same mistake cannot happen a third time.
1. Collect at least two real cases. One case: just fix it.
2. Write why it was possible, in one sentence.
3. Take the strongest option that fits: make it impossible in the types or structure; catch it with a test, lint rule or hook; script the manual step; only then one line in CLAUDE.md.
4. Run the new check on the old mistakes. It must catch them and let normal work pass.
5. Too many existing violations: record today's list and block only new ones.
Deeper: pstack:principle-encode-lessons-in-structure, compound:ce-compound, pstack:reflect, mattpocock:retro, omc:stuck
