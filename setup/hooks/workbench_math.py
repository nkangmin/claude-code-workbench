#!/usr/bin/env python3
"""Small quantitative kernel for the hooks and tools/diagnose.py. Pure functions, no I/O.

These are models with stated assumptions, not measurements: they rank and trigger, they prove nothing.
"""
import math
import zlib

SAMPLE = 65536  # bytes looked at by the information measures, however big the input is

# Assumptions of the routing model; the logs record none of them.
PARALLEL_P, OVERHEAD_C = 0.7, 0.1
CHEAP_COST, STRONG_COST, STRONG_PASS, DEBUG_COST = 1, 3, 0.9, 10
TIERS = ("haiku", "sonnet", "opus")
TIER_COST = {"haiku": CHEAP_COST, "sonnet": STRONG_COST, "opus": 5}
RETRY_PASS = 0.5  # the same model trying again on what it already failed
CEILING = {"architect": "opus", "reviewer": "opus"}  # every other role stops at sonnet


def _num(value, default=0.0):
    """A finite, non-negative float."""
    try:
        value = float(value)
    except (TypeError, ValueError, OverflowError):
        return default
    return value if math.isfinite(value) and value >= 0 else default


def cumulative_cost(base_b, deltas):
    """C = T*B + sum_t (T - t + 1) * delta_t: everything added at turn t is read again until the end."""
    steps = [_num(d) for d in deltas]
    turns = len(steps)
    return turns * _num(base_b) + sum((turns - i) * d for i, d in enumerate(steps))


def reread_tax(base_b, deltas):
    """Cumulative cost over the cost of reading each piece once; 1.0 when there is nothing to reread."""
    once = _num(base_b) + sum(_num(d) for d in deltas)
    return cumulative_cost(base_b, deltas) / once if once and len(deltas) else 1.0


def optimal_reset_turns(handoff_cost_h, growth_rate_g, lo=3, hi=200):
    """N* = sqrt(2H/g): minimizes H/N + g*N/2, the per-turn cost under linear context growth."""
    h, g = _num(handoff_cost_h), _num(growth_rate_g)
    if not g:
        return hi
    return max(lo, min(hi, int(round(math.sqrt(2 * h / g)))))


def cache_effective_cost(fresh, cache_write, cache_read, output, alpha_w=1.25, alpha_r=0.10, beta=5.0):
    """Cost in units of one fresh input token."""
    return _num(fresh) + alpha_w * _num(cache_write) + alpha_r * _num(cache_read) + beta * _num(output)


def cache_hit_ratio(cache_read, total_input):
    total = _num(total_input)
    return min(1.0, _num(cache_read) / total) if total else 0.0


def shannon_entropy(data):
    """Bits per byte, over at most SAMPLE bytes."""
    data = bytes(data[:SAMPLE])
    if not data:
        return 0.0
    n = len(data)
    return -sum(c / n * math.log2(c / n) for c in (data.count(b) for b in set(data))) + 0.0


def info_density(data):
    """Compressed size over raw size of at most SAMPLE bytes; low means repetitive. 1.0 for empty input."""
    data = bytes(data[:SAMPLE])
    if not data:
        return 1.0
    return min(1.0, len(zlib.compress(data, 6)) / len(data))


def context_health(signal_chars, noise_chars, fail_streak=0, repeated_reads=0, lam=1.5):
    """SNR of what entered the context, plus a penalized "free energy" in 0..1.

    free_energy = D / (D + U), where disorder D = noise + lam * (failures + repeats) * 2000 chars.
    """
    signal, noise = _num(signal_chars), _num(noise_chars)
    fails, repeats = _num(fail_streak), _num(repeated_reads)
    disorder = noise + lam * (fails + repeats) * 2000
    total = disorder + signal
    free = disorder / total if total else 0.0
    snr = 10 * math.log10((signal + 1.0) / (noise + 1.0))
    # a short, quiet session is never "rotten": require real volume or a real failure pattern
    rot = (free > 0.6 and total >= 40000) or (fails >= 3 and free > 0.4) or repeats >= 5
    return {"snr_db": snr, "free_energy": free, "rot_warning": rot}


def optimal_parallel_agents(parallel_fraction_p, overhead_c, max_cap=4):
    """k* = floor(sqrt(p / c)), between 1 and max_cap: speedup gain against coordination cost."""
    p, c, cap = min(1.0, _num(parallel_fraction_p)), _num(overhead_c), max(1, int(max_cap))
    if not p:
        return 1
    if not c:
        return cap
    return max(1, min(cap, int(math.floor(math.sqrt(p / c) + 1e-9))))


def bayesian_stuck_prob(consecutive_fails, prior=0.20, p_fail_stuck=0.90, p_fail_solvable=0.30):
    """P(stuck | n failures in a row)."""
    n = min(int(_num(consecutive_fails)), 100)
    prior = min(1.0, _num(prior))
    stuck = prior * min(1.0, _num(p_fail_stuck)) ** n
    fine = (1 - prior) * min(1.0, _num(p_fail_solvable)) ** n
    return stuck / (stuck + fine) if stuck + fine else prior


def expected_model_cost(cost_m, p_pass, debug_cost, blast_radius_r=1.0):
    """E = cost of the attempt + P(fail) * (debugging * how far a bad change spreads)."""
    fail = 1 - min(1.0, _num(p_pass))
    return _num(cost_m) + fail * _num(debug_cost) * max(1.0, _num(blast_radius_r, 1.0))


def escalation_model(role, model="sonnet"):
    """The model for the next try after repeated failure: one tier up if its expected cost is lower than
    retrying, never above the role's ceiling (an implementer is never opus)."""
    top = TIERS.index(CEILING.get(role, "sonnet"))
    now = TIERS.index(model)
    up = min(now + 1, top)
    if up > now and (expected_model_cost(TIER_COST[TIERS[up]], STRONG_PASS, DEBUG_COST)
                     < expected_model_cost(TIER_COST[model], RETRY_PASS, DEBUG_COST)):
        now = up
    return TIERS[min(now, top)]


def damping_state(history):
    """How a run of failures evolves, oldest first: error counts (numbers) or error signatures (hashes).

    "damped" (converging, or too little to say), "undamped" (not improving), "oscillating" (A-B-A)
    or "diverging" (more errors than before). Anything but "damped" means: stop retrying blind.
    """
    items = list(history)[-6:]
    if len(items) < 2:
        return "damped"
    if all(isinstance(x, (int, float)) and not isinstance(x, bool) for x in items):
        if items[-1] > items[-2]:
            return "diverging"
        return "undamped" if items[-1] == items[-2] and items[-1] > 0 else "damped"
    if items[-1] == items[-2]:
        return "undamped"
    return "oscillating" if items[-1] in items[:-2] else "damped"
