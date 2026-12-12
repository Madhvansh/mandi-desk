"""Exact assignment of truck loads to mandis (design-best §6 step 6), with a certificate.

The loads are n identical full loads plus at most one remainder. Every away mandi
takes at most `cap` loads; the origin takes any number. Because the full loads are
identical, once the remainder's mandi is fixed the best full-load assignment is to
take the n best slots (each mandi offers its slot count, each slot worth that
mandi's full-load value). Choosing n elements under per-mandi limits is a matroid,
so greedy by weight is optimal; ordering by (value desc, km asc) makes it optimal
for the lexicographic objective (total value, then fewer km) as well. Trying every
remainder placement therefore finds the optimum exactly; tests/test_solver.py
checks this against brute force over every assignment.
"""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from typing import Callable, Hashable, Optional, Sequence

Value = Callable[[Hashable, float], Optional[float]]
EPS = 1e-6


def split_loads(quantity: float, capacity: float) -> list:
    """Full loads first, then one remainder: 160 q in 70 q trucks -> [70, 70, 20]."""
    if quantity <= 0 or capacity <= 0:
        raise ValueError("quantity and capacity must be positive")
    n_full, rem = divmod(quantity, capacity)
    loads = [capacity] * int(n_full)
    if rem > EPS:
        loads.append(rem)
    return loads


@dataclass
class Plan:
    total: float
    km: float
    assign: list            # mandi for each load, aligned with the input loads
    pairs: tuple = field(default=())

    def key(self):
        return (-round(self.total, 6), round(self.km, 6), self.pairs)


@dataclass
class Solution:
    best: Plan
    runner_up: Optional[Plan]
    placements_tried: int   # remainder placements compared (1 when there is no remainder)


def _shape(loads: Sequence[float]):
    c = Counter(loads)
    if len(c) == 1:
        (size, n), = c.items()
        return size, n, None
    if len(c) == 2:
        (a, na), (b, nb) = sorted(c.items(), key=lambda kv: (-kv[1], -kv[0]))
        if nb == 1:
            return a, na, b
    raise ValueError("loads must be identical full loads plus at most one remainder")


def _plan(loads, full, rem, rem_m, chosen, value, km) -> Plan:
    out, it = [], iter(chosen)
    rem_done = False
    for q in loads:
        if rem is not None and q == rem and not rem_done:
            out.append(rem_m)
            rem_done = True
        else:
            out.append(next(it))
    total = sum(value(m, q) for m, q in zip(out, loads))
    dist = sum(km[m] for m in out)
    return Plan(round(total, 6), round(dist, 6), out, tuple(sorted((str(m), q) for m, q in zip(out, loads))))


def solve_all(loads: Sequence[float], value: Value, names: Sequence[Hashable], origin: Hashable,
              cap: Optional[int], km: dict) -> Optional[Solution]:
    """Best plan, runner-up plan and the number of remainder placements compared.

    value(m, q) is the rupee value of sending q quintals to mandi m, or None when
    m may not take a load of that size. Returns None when no plan exists.
    """
    loads = list(loads)
    full, n_full, rem = _shape(loads)
    vf = {m: value(m, full) for m in names}

    def slots(m):
        return n_full if (m == origin or cap is None) else cap

    rem_options = [None] if rem is None else [m for m in names if value(m, rem) is not None]
    per_rem = []
    for r in rem_options:
        if r is not None and r != origin and cap is not None and cap < 1:
            continue
        cands = []
        for m in names:
            if vf[m] is None:
                continue
            s = slots(m) - (1 if (cap is not None and r is not None and r == m and m != origin) else 0)
            cands.extend([m] * max(0, min(s, n_full)))
        if len(cands) < n_full:
            continue
        cands.sort(key=lambda m: (-vf[m], km[m], str(m)))
        chosen = cands[:n_full]
        best_r = _plan(loads, full, rem, r, chosen, value, km)
        # the best plan for this placement that differs from best_r: one exchange away (matroid)
        alt = None
        rest = cands[n_full:]
        for i in range(len(chosen)):
            if i + 1 < len(chosen) and chosen[i + 1] == chosen[i]:
                continue                       # only the last copy of each mandi matters
            for u in dict.fromkeys(rest):
                if u == chosen[i]:
                    continue
                trial = chosen[:i] + chosen[i + 1:] + [u]
                p = _plan(loads, full, rem, r, trial, value, km)
                if alt is None or p.key() < alt.key():
                    alt = p
        per_rem.append((best_r, alt))
    if not per_rem:
        return None
    per_rem.sort(key=lambda t: t[0].key())
    best = per_rem[0][0]
    pool = [t[0] for t in per_rem[1:]] + [t[1] for t in per_rem if t[1] is not None]
    pool = [p for p in pool if p.pairs != best.pairs]
    runner = min(pool, key=Plan.key) if pool else None
    return Solution(best, runner, len(rem_options))


def solve(loads, value, names, origin, cap, km):
    """(total, assignment) of the best plan; the shape tests/test_solver.py expects."""
    sol = solve_all(loads, value, names, origin, cap, km)
    if sol is None:
        return None, None
    return sol.best.total, sol.best.assign


def drop_margin(loads, value, names, origin, cap, km, mandi) -> Optional[float]:
    """How far mandi's price (rupees per quintal) can fall before the best plan sends less there.

    Prices at one mandi falling by d per quintal lower every plan by d times the
    quantity it sends there. The current plan stops being best at the smallest d
    where a plan sending less there catches up:
        d* = min over levels l below the current quantity q* of (V* - V_l) / (q* - l),
    where V_l is the best plan sending exactly l quintals to that mandi.
    None when the plan sends nothing there or no plan with less exists.
    """
    sol = solve_all(loads, value, names, origin, cap, km)
    if sol is None:
        return None
    loads = list(loads)
    best = sol.best
    q_star = sum(q for m, q in zip(best.assign, loads) if m == mandi)
    if q_star <= 0:
        return None
    full, n_full, rem = _shape(loads)
    others = [m for m in names if m != mandi]
    limit = n_full if (mandi == origin or cap is None) else cap
    vf, vr = value(mandi, full), (value(mandi, rem) if rem is not None else None)
    margin = None
    for a in range(0, min(limit, n_full) + 1):
        for b in ((0, 1) if rem is not None else (0,)):
            if a + b > limit and mandi != origin:
                continue
            if (a and vf is None) or (b and vr is None):
                continue
            level = a * full + (b * rem if b else 0)
            if level >= q_star - EPS:
                continue
            sub = [full] * (n_full - a) + ([rem] if (rem is not None and not b) else [])
            here = a * vf if a else 0.0
            here += vr if b else 0.0
            if sub:
                s = solve_all(sub, value, others, origin, cap, km)
                if s is None:
                    continue
                v_l = here + s.best.total
            else:
                v_l = here
            d = (best.total - v_l) / (q_star - level)
            if margin is None or d < margin:
                margin = d
    return None if margin is None else round(max(margin, 0.0), 6)
