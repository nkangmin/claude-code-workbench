# Research recipes

## survey
Goal: a decision table someone can act on.
1. Write the decision and the 3-5 criteria before searching. Weight them if the user has preferences.
2. Split into at most 4 questions that do not overlap, one `web-reader` each: claim, URL, date, primary or secondary, 10 lines.
3. Search in at most 3 rounds. Each round adds the names the sources really use and drops dead ends. Stop when a round adds nothing; say what is still missing. Prefer the maker's own page for specs, price and license, and independent sources for quality and problems.
4. Look for the strongest case against your favorite. Record conflicts instead of averaging them.
5. Table: option, criteria, evidence, date checked. Then one recommendation and what would change it.
Deeper: mattpocock:research, autoresearch:autoresearch, addyosmani:source-driven-development, ecc:market-research, ecc:competitive-report-structure, ecc:iterative-retrieval, deep-research:research, deep-research:research-deep, deep-research:research-add-items, deep-research:research-add-fields, deep-research:research-report, knowledge-work:search-strategy, knowledge-work:search, knowledge-work:knowledge-synthesis, knowledge-work:digest, knowledge-work:source-management, scientific-skills:literature-review, scientific-skills:paper-lookup, scientific-skills:market-research-reports

## factcheck
Goal: each claim is confirmed, false, outdated or unconfirmed.
1. Break the text into single claims. Check the ones that change a decision first.
2. Find the original source, not an article repeating it. Note its date.
3. Two independent sources for an important claim. Copies of one source count as one. A benchmark or survey number: run data:trust first.
4. Verdict per claim with URL, date and the exact wording that supports it.
Deeper: data:trust, caveman:caveman-evidence-review, ecc:scientific-thinking-scholar-evaluation, scientific-skills:scientific-critical-thinking, scientific-skills:peer-review

## explain
Goal: a beginner can repeat it in their own words.
1. Start with what it is for and one everyday example.
2. Add one layer at a time. Each new term gets a plain meaning once.
3. Say where the simple picture stops being true.
Deeper: pstack:teach, compound:ce-explain, playground:concept-map, scientific-skills:hypothesis-generation.

## verify
Goal: no conclusion without evidence.
1. `research_ledger.py REPORT`: every claim has a source, a good URL and a date.
2. Open the source of each key claim again. Does it say this, as strongly?
3. Search once for the opposite conclusion.
4. Separate confirmed, conflicting and unknown in the report.
5. High stakes: a fresh `reviewer` gets the report and the links, and looks for leaps.
Deeper: omc:verify, scientific-skills:citation-management

## simplify
Goal: the decision and its evidence only.
1. Put the recommendation first. Cut options that no reader would choose, but name them.
2. Keep one best source per claim. Keep disagreement and uncertainty.
Report what was cut.

## prevent
Goal: a wrong or stale claim is not repeated.
1. Collect at least two wrong claims and how they got in (old page, copied source, guess).
2. Add a check: `--max-age-days`, a list of primary sources for the topic, or a required date column.
3. Run it on the old report. It must flag the old mistake.
