# Document recipes

Word, PDF, slide and spreadsheet originals are never overwritten. Save a new version next to them or in `output/`.

## draft
Goal: a reader can decide or act after the first paragraph.
1. One line: who reads it, and what they decide or do afterwards. Then length limit and format. Pick one kind and link instead of mixing: tutorial (learn by doing), how-to (steps to a goal), reference (facts to look up), explanation (why).
2. Gather facts with a source and date for each. Mark what is confirmed, estimated and unknown.
3. Outline as full-sentence headings. Read only the headings: the argument must hold.
4. First three sentences: conclusion, key number, action needed.
5. Write section by section. One idea per paragraph, plain words, a term explained once at first use, one name per thing. Claims a reader can check: "builds in 40 s", not "fast". Source or "estimate" stands in the same sentence.
6. Read as a stranger. Delete each sentence whose removal loses nothing.
7. `doc_lint.py --style PATH`, then check each number against its source.
Deeper: pstack:technical-writing, mattpocock:writing-shape, mattpocock:writing-beats, anthropic-skills:internal-comms, omc:doc-delivery, ecc:article-writing, omc:technical-writing, knowledge-work:documentation, knowledge-work:stakeholder-update, scientific-skills:scientific-writing, scientific-skills:markdown-mermaid-writing

## edit
Goal: better text, same facts and same voice.
1. List the facts, names, numbers, quotes and promises. None may change unless asked.
2. Fix in this order: wrong or missing content, order, paragraphs, sentences, words.
3. Remove filler, repeated points, empty contrast ("not X but Y"), vague praise, stacked adjectives, trailing clauses that add no fact ("ensuring..."), lists padded to three, unnamed experts, a second hedge, and any sentence that would fit another project unchanged. Korean forms too: "~를 통해", "~할 수 있도록 지원합니다", "단순한 X를 넘어". Keep the author's terms, quotes and safety wording. A rule that makes the sentence worse: leave the sentence.
4. Compare with the original for changed meaning. Show the before and after of meaningful changes, and the length before and after.
Deeper: pstack:unslop, compound:ce-noslop, i-have-adhd:i-have-adhd, omc:technical-writing

## review
Goal: problems that would mislead or stop the reader.
1. Read once as the target reader and note where you stop, doubt or reread.
2. Check claims against sources, then numbers, then dates, then names and links.
3. Look for: missing decision, missing owner or date, contradiction, a claim stronger than its evidence, an unanswered obvious question.
4. Report by severity with the exact place and a replacement sentence.
5. Important document: two fresh readers. One gets only the document and says what it means and what is missing; one gets it with the sources and says what is wrong.
Deeper: compound:ce-doc-review, playground:document-critique, ecc:santa-method, scientific-skills:peer-review

## summarize
Goal: short and still true.
1. Keep the conclusion, decisions, numbers with units, conditions, exceptions, owners and dates.
2. Work from the source in ranges, never from memory of it. Never upgrade "may" to "will".
3. Put a page or heading reference on each point. Say what was left out.
4. Check backwards: each sentence of the summary must be found in the source.
Deeper: knowledge-work:digest, knowledge-work:knowledge-synthesis

## spec
Goal: two people would build the same thing from it.
1. Ask what the user wants to be different afterwards, one question at a time, with a recommended answer. Stop when answers no longer change the plan.
2. Write: problem, goal with a number, users and situations, behavior with examples, out of scope, risks, open questions.
3. Each requirement is testable. Replace "fast", "easy" and "appropriate" with a number or an example.
Deeper: mattpocock:grilling, superpowers:brainstorming, spec-kit:spec-template, openspec:spec, addyosmani:spec-driven-development, knowledge-work:write-spec.

## slides
Goal: each slide makes one point.
1. Write the list of slide titles as sentences. That list alone must tell the story.
2. One message, one picture or chart per slide. Details go to notes or an appendix.
3. Number on a slide: unit, date, source in small text.
4. Look at each rendered slide for overflow, overlap and unreadable text.
Deeper: anthropic-skills:theme-factory, ecc:frontend-slides

## verify
Goal: every claim stands, and the document does its job.
1. `doc_lint.py --style PATH`: no broken link, empty placeholder, skipped heading or stock phrase left.
2. List each thing asked, and each number, date, name and quote with its source. No source, or checked before the last edit: UNPROVEN. Remove it or mark it unconfirmed.
3. Read only the headings, then only the first paragraph. Is the decision or action clear?
4. Look for what should fail: a wrong link, an outdated price, a contradiction between sections.
5. Open the final file in its real format and check page count, tables and page breaks.
6. Important document: a fresh `reviewer` gets the document and the reader's goal, not your notes.
Deeper: omc:verify

## simplify
Goal: shorter, same decision.
1. Write the purpose in one sentence, from the first request and the latest one.
2. For each section: what would the reader do wrong without it? Nothing: cut it.
3. Merge repeated points into the strongest place. Turn long comparisons into a table.
4. Conditions, warnings, legal text and rules the user set stay, or you ask.
Report length before and after and what was cut.
Deeper: pstack:no-prose, pstack:sharpen, caveman:caveman.

## prevent
Goal: the same correction is not needed a third time.
1. Collect at least two corrections the user made.
2. Strongest option that fits: a template with required fields, a glossary for `doc_lint.py --glossary`, a maximum with `--max-chars`, then one line of instruction.
3. Run the new check on the old draft. It must flag the old mistake.
