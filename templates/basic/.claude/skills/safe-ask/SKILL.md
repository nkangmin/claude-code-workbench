---
name: safe-ask
description: Use when a change request is broad or vague ("fix everything", "refactor this", in any language) and names no clear files or finish line. Confirms the scope before any edit.
argument-hint: "[request]"
---
Request: $ARGUMENTS

Before editing anything, look only as much as needed to name the files (search, do not read everything), then reply in the user's language with exactly:
1. **Goal** as you understand it, one line.
2. **Files** you would change (names or folders, and about how many).
3. **Risk** low, medium or high, with the reason, and how to undo it (Esc stops, /rewind goes back, or commit with git first).
4. **Proceed?** One question. Offer a smaller first step if the scope is large.

Wait for the answer. After a yes, do only the listed scope; if it grows, say so and ask again.
