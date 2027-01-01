# Design recipes

Source files (PSD, AI, Figma exports, photos, brand assets) are never overwritten. Export copies.

## create
Goal: a screen that looks chosen for this product, and one action is obvious.
1. Write: who looks at it, where, the one action, existing colors, fonts and components. Existing system wins over any suggestion here.
2. No system yet: run the design search below for style, palette and font pairs that fit the product type, then pick one direction and say why. A choice that sets the brand: show 2-3 directions and let the user choose.
3. Real content first. Never invent logos, customers, numbers or quotes.
4. Build structure, then type, spacing, color, motion. One main button per screen.
5. Build the empty, loading, error and very long text states.
6. Look at widths 375, 768 and 1440. Fix and look again, at most 3 rounds, then list what is left.
Design search: `python3 <library>/vendor/ui-ux-pro-max/scripts/search.py "<product and mood>" --design-system` (also `--domain style|color|typography|ux|chart`).
Deeper: impeccable:new-work, anthropic-skills:frontend-design, hallmark:hallmark, taste:taste-skill, impeccable:craft-floor, knowledge-work:user-research, knowledge-work:research-synthesis, knowledge-work:ux-copy.

## refine
Goal: the same design, visibly better at the thing that was wrong.
1. Capture the current screen. Name the problem in terms of the user's task, not taste.
2. Keep the identity, text and everything outside the request.
3. Pick one lens per pass: layout, type, color, copy, motion, edge cases.
4. Show before and after at the same width.
Deeper: impeccable:polish, impeccable:layout, impeccable:typeset, impeccable:colorize, impeccable:clarify, impeccable:harden, impeccable:quieter, impeccable:bolder, ecc:make-interfaces-feel-better

## audit
Goal: a ranked list of problems with evidence.
1. Fix the scope: screen, user, the one main task. Change nothing. `design_lint.py --taste PATH` for the repeatable findings.
2. In a browser: keyboard only, 200% zoom, widths 375, 768, 1440, reduced motion, slow loading. Read only from code: mark it INFERRED. Not measurable: list it as unknown, never estimate.
3. Text contrast 4.5:1 or more, body text 16px or more, touch targets 44px, visible focus, labels on inputs.
4. Each finding: where, who is blocked, severity, fix. Separate rule failures from opinions.
5. Fix or redo? Score ten principles 0-3 with `<library>/design-audit/rubric.md`: the worst instance counts, the lower score when unsure. Save `{"designExists": true, "scores": {"1": 2, ...}, "evidence": {"1": "...", ...}}` with all ten keys and run `python3 <library>/design-audit/verdict.py CARD.json`. Use its answer as printed; never rescore to change it.
6. REFINE: keep what scored 3, fix 3-5 things in order. REDESIGN: name what stays (at least brand colors and logo), what goes, and how users move over.
Deeper: impeccable:audit, impeccable:critique, addyosmani:accessibility-engineering, omc:design-audit, omc:visual-qa, knowledge-work:accessibility-review, knowledge-work:design-critique

## match
Goal: the screen matches the reference image, with no must-fix difference left.
1. Same size, side by side: reference and a fresh screenshot.
2. List each difference with place and amount ("menu gap 12px, reference 16px"), in this order: layout, spacing, type, color, hierarchy.
3. Mark each must fix or acceptable, with the edit that fixes it. No percentage score: it changes between looks at the same picture.
4. A pixel comparison finds places, it does not judge.
5. Fix and look again, at most 3 rounds, then list what is left.
Deeper: omc:visual-verdict, omc:visual-qa

## system
Goal: tokens and components that remove repeated decisions.
1. Inventory real values in the code. Count repeats; do not invent new ones.
2. Three layers: raw value, meaning, component. Components use meaning names only.
3. Include states: hover, focus, disabled, error, loading, dark mode if it exists.
4. Write DESIGN.md from what exists, then move one screen to it and compare before the rest.
Deeper: impeccable:extract, impeccable:document, ui-ux-pro-max:SKILL, ecc:design-system, knowledge-work:design-system, knowledge-work:design-handoff

## graphic
Goal: one message readable at its real size.
1. Fix size, medium, viewing distance, required text and brand assets.
2. One focal point. Check it at thumbnail size and in grayscale.
3. Deliver editable source and export separately. Check spelling of all text in the image, Korean included.
Deeper: anthropic-skills:canvas-design, taste:taste-skill.

## verify
Goal: you saw it work at real sizes.
1. Render it and look: 375, 768, 1440. No cut text, overlap or sideways scroll. Not rendered, or seen before the last edit: UNPROVEN, never passed.
2. Do the main action once normally, once with wrong input, once twice in a row.
3. Keyboard only from top to the main action, with visible focus.
4. `design_lint.py --taste PATH` has no unexplained finding.
5. Put in a 60-character name, no data and a failed request. The layout must hold.
6. New brand or public page: a fresh `reviewer` gets the screenshots and the one action, not your reasons.
Deeper: omc:visual-verdict

## simplify
Goal: the purpose is clear in 2 seconds.
1. Write the one action. Remove or demote whatever competes with it.
2. Cut in this order: decoration without meaning, repeated text, extra borders and boxes, extra colors, extra steps.
3. Focus styles, labels, error messages and warnings stay.
4. Compare before and after side by side; count elements and clicks.
Deeper: impeccable:distill, impeccable:quieter.

## prevent
Goal: a repeated visual mistake is caught without looking.
1. Collect at least two real cases with screenshots.
2. Strongest option that fits: a token or component that cannot express the mistake, a lint or visual test, a checklist in DESIGN.md.
3. Run it on the old screen. It must fail there and pass on a good one.
