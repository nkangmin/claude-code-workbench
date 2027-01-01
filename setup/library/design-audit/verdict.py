#!/usr/bin/env python3
"""Verdict of a design audit, computed from a scorecard instead of chosen: python verdict.py CARD.json

CARD.json: {"designExists": bool, "scores": {"1".."10": 0-3}, "evidence": {"1".."10": text}}.
NEW: no design yet. REFINE: total of 20 or more and no 0. REDESIGN: otherwise. An invalid card exits 1 and names the problem.
Ported to Python from oh-my-claudecode skills/design-audit/scripts/verdict.mjs (MIT, Copyright (c) 2025 Yeachan Heo),
which ports the rule of claude-mem plugin/skills/design-is/SKILL.md (Apache-2.0).
"""
import json
import sys

KEYS = [str(n) for n in range(1, 11)]
PASS_TOTAL = 20
LOAD_BEARING = {2, 4, 6}


def problem(card):
    """What is wrong with the card, or None."""
    if not isinstance(card, dict):
        return "scorecard must be a JSON object"
    if not isinstance(card.get("designExists"), bool):
        return "designExists must be true or false"
    if not card["designExists"]:
        return None
    for field in ("scores", "evidence"):
        if not isinstance(card.get(field), dict):
            return '%s must be an object keyed "1" to "10"' % field
        extra = [k for k in card[field] if k not in KEYS]
        if extra:
            return "%s has unknown principle %s" % (field, extra[0])
    for key in KEYS:
        score, text = card["scores"].get(key), card["evidence"].get(key)
        if type(score) is not int or not 0 <= score <= 3:
            return "principle %s: score must be a whole number from 0 to 3, got %s" % (key, json.dumps(score))
        if not isinstance(text, str) or not text.strip():
            return "principle %s: evidence is missing or empty" % key
    return None


def judge(card):
    if not card["designExists"]:
        return {"total": None, "verdict": "NEW", "zeros": [], "keep": [], "note": None}
    scores = {int(k): card["scores"][k] for k in KEYS}
    total = sum(scores.values())
    zeros = [n for n in scores if scores[n] == 0]
    note = "zero-on-non-load-bearing" if total >= PASS_TOTAL and zeros and not LOAD_BEARING & set(zeros) else None
    return {"total": total, "verdict": "REFINE" if total >= PASS_TOTAL and not zeros else "REDESIGN",
            "zeros": zeros, "keep": [n for n in scores if scores[n] == 3], "note": note}


def main(argv):
    if len(argv) != 1:
        print("usage: verdict.py CARD.json", file=sys.stderr)
        return 1
    try:
        with open(argv[0], encoding="utf-8-sig") as f:
            card = json.load(f)
    except (OSError, ValueError, RecursionError) as error:
        print("verdict: cannot read scorecard: %s" % error, file=sys.stderr)
        return 1
    wrong = problem(card)
    if wrong:
        print("verdict: " + wrong, file=sys.stderr)
        return 1
    print(json.dumps(judge(card), indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
