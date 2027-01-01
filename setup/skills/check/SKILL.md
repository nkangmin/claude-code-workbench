---
name: check
description: Review your current changes before saving them - bugs, leaked secrets, missing tests - explained in plain words
disable-model-invocation: true
argument-hint: "[files or a concern]"
---
Anything typed after the command says what to look at. Change nothing during the check.

1. **Collect** Look at the uncommitted changes with git, including new files. Without git, ask which files changed. Do not open files that hold secrets; only report that one is about to be saved.
2. **Review** Look for, in this order: passwords or keys in the changes; data loss or a security hole; wrong behavior and edge cases; changes nobody asked for; missing tests. Skip style. For a large or risky change use the `reviewer` agent.
3. **Verify** Run the tests if the project has them, then use the change the way a person would: once normally, once with a wrong input, once repeated or interrupted. Only where that touches no real data or service. Say plainly what was not run.
4. **Report** in the user's language, at most 15 lines: a verdict (safe to save, fix first, or unsure), then each finding with `path:line`, what could go wrong in everyday words, and the fix. No findings is a valid answer; do not invent any.

Fix only after the user says which findings to fix.
