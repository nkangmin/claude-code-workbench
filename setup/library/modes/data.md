# Data recipes

Every recipe: the source files are never changed. Read them, write results to `output/`, and keep the script that made each number.

## clean
Goal: a cleaned copy whose every difference from the source is explained.
1. `data_profile.py FILE` for each input. Note rows, blanks, duplicates, types, units, date formats, encoding.
2. Write the rules before touching data: for each problem, the action (keep, fix, drop, flag) and the reason. Ask only about rules that change totals.
3. More than 10 files or groups of the same kind: finish one, check it, then do the rest.
4. Save a script that reads the source and writes `output/<name>_clean.<ext>` plus `output/<name>_rejected.<ext>`. Dropped rows go to the rejected file, never away.
5. `data_profile.py --compare SOURCE OUTPUT --key KEY --sum COLS`. Explain each difference in rows, blanks, duplicates and sums.
6. Compare 5 rows by hand: the largest value, the smallest, one with a blank, two at random.
Identifiers with leading zeros, phone numbers and codes are text. Money is Decimal. Do not fill a blank with a guess.
Deeper: knowledge-work:explore-data, scientific-skills:exploratory-data-analysis, scientific-skills:polars

## analyze
Goal: each number can be recomputed by someone else.
1. Turn the question into a metric: numerator, denominator, filter, period, unit. Two readings possible: show both or ask.
2. Profile, then check the join: row count before and after, unmatched keys on both sides.
3. Compute in a saved script. Print N, filter and date range with every result.
4. Cross-check each headline number a second way (other grouping, other tool, or a sample by hand).
5. Explain a surprising number before reporting it: what limits it, what else it could be measuring.
6. Separate confirmed values from estimates and never add them together.
Deeper: pstack:principle-explain-the-number, pstack:benchmark-checklist, caveman:caveman-evidence-review, omc:data-analysis, ecc:metric-reconciliation, knowledge-work:analyze, knowledge-work:statistical-analysis, knowledge-work:data-context-extractor, scientific-skills:statistical-analysis, scientific-skills:statistical-power, scientific-skills:experimental-design, scientific-skills:statsmodels, scientific-skills:scikit-learn, scientific-skills:shap

## merge
Goal: joined data with no silent loss or duplication.
1. Profile both sides. Prove the key is unique where it must be; list the keys that repeat.
2. Normalize keys in the script (spaces, case, full-width characters, NFC for Korean names, leading zeros), never in the source.
3. Join, then report matched, left only, right only and multiplied rows. Save the unmatched keys.
4. Totals of the joined data must equal the source totals minus the listed unmatched rows.
Deeper: ecc:metric-reconciliation

## visualize
Goal: one chart answers one question.
1. Write the sentence the chart must prove. Change over time: line. Comparing items: bar. Looking up exact values: table.
2. Start bars at zero, sort by value, label units and the date of the data, show N.
3. Use color for one meaning and never as the only signal.
4. Compare the plotted numbers with the script's output, then look at the rendered chart.
5. Many variables to explore: build one HTML page with filters from playground:data-explorer.
Deeper: playground:data-explorer, ui-ux-pro-max:SKILL (its search script, `--domain chart`), omc:graph-design, ecc:dashboard-builder, knowledge-work:data-visualization, knowledge-work:create-viz, knowledge-work:build-dashboard, scientific-skills:scientific-visualization, scientific-skills:matplotlib, scientific-skills:seaborn

## query
Goal: a correct, read-only query.
1. Read the schema and 5 rows. Never guess a column.
2. Read-only connection, LIMIT while exploring. Any write or schema change is L3: plan and ask first.
3. Check join fan-out, NULL handling, time zone and the edges of date ranges.
4. Check the result against a count or sum taken by a simpler query.
Deeper: knowledge-work:sql-queries, knowledge-work:write-query

## trust
Goal: know whether a comparison, score, survey or benchmark can carry a decision. Read only.
1. Name who made the thing, set the pass mark and when, labeled, scored, split and summarized, each with its source. One party in two roles is a point to check, not a verdict.
2. The reference must come from outside: fixed labels, another source or a fixed rule. One made or corrected by the thing under test does not count.
3. Look for: test items seen earlier; a weak or missing baseline; criteria written after a look; a scorer that rewards format; a judge tied to the maker; a split chosen after results; metric, subset or stopping point picked afterwards; a subject that knows it is tested.
4. Each finding: evidence (file and line), how much of the result hangs on it, the smallest fix, the risk left.
5. Verdict first. PASS: every check made, sources shown, nothing changes the conclusion. FAIL: shown evidence breaks it. INCONCLUSIVE: cannot be settled, including any missing source.
Numbers carry unit, date, denominator and number of runs.
Deeper: omc:eval-integrity

## verify
Goal: the result matches the source, and the source is untouched.
1. `workbench_originals.py status`: no source file changed.
2. Run the script again from the source. Same output.
3. `data_profile.py --compare` table: rows, blanks, duplicates, sums. Every difference has a reason.
4. Trace 5 rows from output back to source: largest, smallest, one with a blank, two at random.
5. Put in a bad row (wrong type, duplicate key, blank key). It must be flagged, not absorbed. A check not run, or run before the last change, is UNPROVEN, never passed.
6. Money, legal or published numbers: a fresh `reviewer` gets the script, the source profile and the output, not your conclusion.
Report: each number with unit, date of the data, source file, filter and N.
Deeper: omc:verify, knowledge-work:validate-data

## simplify
Goal: fewer steps and columns, same numbers.
1. Write the decision the data supports. Drop metrics and columns that do not change it.
2. Save current outputs, shorten the script, rerun, and compare: numbers must be identical.
3. Merge steps that only reformat. Keep each validation, the rejected file and the source paths.
Report columns and steps before and after.

## prevent
Goal: a data mistake that happened twice is caught by the script.
1. Collect the real bad rows or wrong totals, at least two.
2. Add an assertion to the script: key unique, sum equal, allowed values, date range, row count within bounds. It stops the run and names the row.
3. A manual step done three times becomes a script or a template with a fixed column list.
4. Test the assertion with the old bad rows, then with a good file.
