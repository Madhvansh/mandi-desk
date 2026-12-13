"""Run both implementations (this server's tools and checker/check_answer.py) over a grid of real-data
questions and compare every headline number. Needs duckdb and pandas.

    python -I scripts/differential.py            writes eval/DIFFERENTIAL.md and eval/differential.json
"""
import datetime as dt
import importlib.util
import itertools
import json
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.stdout.reconfigure(encoding="utf-8")
os.environ.setdefault("MANDI_CACHE", str(ROOT / ".cache" / "differential"))

from mandi_desk import rule, tools          # noqa: E402
from mandi_desk.agree import checker_args, compare_results, load_checker  # noqa: E402
from mandi_desk.db import store             # noqa: E402

ORIGINS = ["Lasalgaon", "Lasalgaon(Niphad)", "Lasalgaon(Vinchur)", "Pimpalgaon Baswant", "Yeola", "Nashik",
           "Sinner", "Chandwad", "Manmad", "Satana", "Kalvan", "Devala", "Malegaon", "Niphad"]


def cases(s):
    out = []
    for o, q, cap, est, (v, as_of) in itertools.product(
            ORIGINS, [70, 160, 230], [None, 1], ["latest", "median"],
            [("Red", None), ("Red", "2026-11-20"), ("Unhali", "2026-09-15")]):
        out.append(("plan_trucks", {"commodity": "Onion", "origin": o, "quantity_qtl": q, "variety": v,
                                    "max_trucks_per_mandi": cap, "estimator": est, "as_of": as_of}))
    for o, q in itertools.product(["Lasalgaon", "Yeola", "Pimpalgaon Baswant"], [100, 250]):
        out.append(("plan_trucks", {"commodity": "Onion", "origin": o, "quantity_qtl": q, "variety": "Red",
                                    "max_trucks_per_mandi": 1, "min_winning_days": 3}))
        out.append(("plan_trucks", {"commodity": "Onion", "origin": o, "quantity_qtl": q, "variety": "Red",
                                    "commission_paid_by_seller": True, "truck_capacity_qtl": 100, "max_km": 80}))
        out.append(("plan_trucks", {"commodity": "Onion", "origin": o, "quantity_qtl": q, "variety": "Red",
                                    "strict_variety": True, "max_trucks_per_mandi": 2}))
    # decision D8: an origin with no price (it never trades the produce, or its yard was shut for Diwali)
    for o, c, q, cap in itertools.product(["Lasalgaon", "Yeola", "Lasalgaon(Vinchur)", "Satana"], ["Tomato", "Potato"],
                                          [70, 160, 230], [None, 1, 2]):
        out.append(("plan_trucks", {"commodity": c, "origin": o, "quantity_qtl": q, "max_trucks_per_mandi": cap}))
    for o, as_of, md in itertools.product(["Lasalgaon", "Pimpalgaon Baswant", "Yeola"], ["2026-11-11", "2026-11-12"],
                                          [1, 2, 4]):
        out.append(("plan_trucks", {"commodity": "Onion", "origin": o, "quantity_qtl": 160, "variety": "Red",
                                    "as_of": as_of, "min_reporting_days": md, "max_trucks_per_mandi": 2}))
    pairs = [("Lasalgaon(Vinchur)", "Lasalgaon"), ("Lasalgaon", "Nashik"), ("Lasalgaon", "Sinner"),
             ("Yeola", "Lasalgaon"), ("Lasalgaon(Niphad)", "Pimpalgaon Baswant"), ("Chandwad", "Lasalgaon")]
    for (o, d), quote, (f, t), k in itertools.product(pairs, [500, 1400, 4000], [("2026-12-05", "2026-12-11"),
                                                      ("2026-11-28", "2026-12-04"), ("2026-11-01", "2026-11-30")], [None, 3]):
        out.append(("check_trip_quote", {"commodity": "Onion", "origin": o, "destination": d, "quantity_qtl": 20,
                                         "trip_cost_rs": quote, "date_from": f, "date_to": t, "variety": "Red",
                                         "min_winning_days": k}))
    # The manager's rules on a quote, alone and together, both ways along each road: each rule is feasible,
    # impossible (even a free trip fails it) or short of matched days, and a quote that meets them all exists only
    # when every rule is feasible. The first grid never asked for both rules, which is how a wrong combined
    # figure went through with 108 of 108 agreeing.
    for (o, d), (f, t), (k, total), quote in itertools.product(
            pairs + [(d, o) for o, d in pairs],
            [("2026-12-05", "2026-12-11"), ("2026-11-28", "2026-12-04"), ("2026-11-01", "2026-11-30")],
            [(None, True), (1, False), (1, True), (3, True), (4, False), (4, True), (7, False), (7, True)], [None, 1400]):
        out.append(("check_trip_quote", {"commodity": "Onion", "origin": o, "destination": d, "quantity_qtl": 20,
                                         "trip_cost_rs": quote, "date_from": f, "date_to": t, "variety": "Red",
                                         "min_winning_days": k, "require_break_even_total": total}))
    for c, (f, t), g, st in itertools.product(["Onion", "Tomato", "Potato"], [("2026-11-01", "2026-11-30"),
                                              ("2026-07-01", "2026-07-31")], ["market", "district"], ["median", "mean", "max"]):
        out.append(("compare_prices", {"commodity": c, "date_from": f, "date_to": t, "group_by": g, "stat": st, "limit": 10}))
    for m, d in itertools.product(["Lasalgaon", "Pimpalgaon Baswant", "Nashik", "Pune", "Kamthi", "Vinchur"],
                                  ["2026-12-10", "2026-11-10", "2026-08-03"]):
        out.append(("get_prices", {"commodity": "Onion", "market": m, "date": d}))
    return [(t, {k: v for k, v in a.items() if v is not None}) for t, a in out]


def ours(s, tool, a):
    fn = {"plan_trucks": rule.plan_trucks, "check_trip_quote": rule.check_trip_quote,
          "compare_prices": tools.compare_prices, "get_prices": tools.get_prices}[tool]
    return fn(s, a)


FOUND = """## What the comparison found (13 Dec 2026, first run: 549 of 684 agreed)

Bugs in this server's tools, now fixed, each with a regression test in `tests/test_tools.py`:

- **The one-truck track record ignored the manager's winning-days rule.** The full-plan replay applied it; the
  one-truck replay did not, so "Lasalgaon, at most one truck per mandi, only yards that won on 3 of 7 days"
  reported 6 wins where the rule would have sent no truck on any of those days.
- **A transporter's quote with no shared reporting day returned an empty answer** instead of saying so. In
  November Nashik reported only Unhali onion, so a Red-onion quote to Nashik cannot be tested; the tool now
  says exactly that.
- **The price-drop margin was in net terms although its label speaks of the price.** When the seller pays the
  4% commission, a price fall of Rs d cuts the net by Rs 0.96 d; the margin is now in price terms.

## A bug the comparison missed

- **Found by hand, not by the comparison (both sides agreed):** the quote tool published a "highest quote that
  meets all your rules" when no quote met them. Asked for
  at least 4 winning days and no loss overall on Vinchur to Lasalgaon, 5 to 11 Dec, it gave ₹666, the break-even
  figure, though Lasalgaon paid more on only 3 of the 6 days, so no quote wins 4. With the two yards reversed it
  gave a break-even quote of −₹667. Each rule is now feasible, impossible or short of matched days, and the
  combined figure exists only when every rule is feasible (`tests/test_quote_rules.py`).

Bugs in the comparison itself, also fixed: trucks were matched by mandi, which fails when several trucks go
to one mandi; and a quote's rules were compared one ceiling at a time, never together, so both implementations
agreed on every part while one published a combined figure that the parts ruled out. The comparison now holds
each rule's state, each ceiling and the combined figure, and "no figure" must match "no figure". The same
change found that the checker also returned a negative break-even quote.

## Differences of definition, not bugs

- **Kalyan's district.** Agmarknet published "Kalyan APMC" under Palghar until 1 Sep and "APMC Kalyan" under
  Thane afterwards. This server counts both under Thane, where Kalyan is (data/README.md); the checker uses
  each row's published district. Only district rankings in June to August differ.
- **Price-drop margin.** The checker's margin is the fall before a mandi drops out of the plan entirely; ours
  is the fall before the plan changes at all, which can be smaller when one load can move on its own. Brute
  force agrees with ours (`tests/test_solver.py`), so margins are compared only where the two coincide.
"""


def main():
    s = store()
    mod, ds = load_checker(s.data_dir)
    rows, t0 = [], time.time()
    for tool, a in cases(s):
        env = ours(s, tool, a)
        try:
            theirs = mod.check(tool, checker_args(tool, a, env), dataset=ds)
            v = compare_results(tool, env, theirs)
        except Exception as e:
            v = {"status": "error", "checked": [], "differences": [{"field": "checker raised", "ours": None,
                                                                    "theirs": f"{type(e).__name__}: {e}"[:200]}]}
        rows.append({"tool": tool, "args": a, "answered": env.get("answer") is not None, **v})
    took = time.time() - t0
    by = {}
    for r in rows:
        b = by.setdefault(r["tool"], {"cases": 0, "agree": 0, "disagree": 0, "error": 0, "answered": 0, "numbers": 0})
        b["cases"] += 1
        b[r["status"]] = b.get(r["status"], 0) + 1
        b["answered"] += r["answered"]
        b["numbers"] += len(r["checked"])
    (ROOT / "eval" / "differential.json").write_text(json.dumps(rows, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    md = ["# Two implementations, one answer", "",
          f"`scripts/differential.py`, {dt.date.today().isoformat()}: {len(rows)} questions over the real data, each answered by "
          "this server's tools and by `checker/check_answer.py` (written separately from the spec and the CSVs, pandas, "
          "no DuckDB), from the same resolved inputs. Every headline number compared.", "",
          "| tool | questions | answered | agree | disagree | errors | comparisons |", "| --- | --- | --- | --- | --- | --- | --- |"]
    for t, b in by.items():
        md.append(f"| {t} | {b['cases']} | {b['answered']} | {b['agree']} | {b.get('disagree', 0)} | {b.get('error', 0)} | {b['numbers']} |")
    md += ["", f"Run time {took:.0f} s.", "", FOUND]
    bad = [r for r in rows if r["status"] != "agree"]
    if bad:
        md += ["## Disagreements in this run", ""]
        for r in bad[:60]:
            md.append(f"- `{r['tool']}` {json.dumps(r['args'], ensure_ascii=False)}: "
                      + "; ".join(f"{d['field']}: ours {d['ours']}, theirs {d['theirs']}" for d in r["differences"][:3]))
    (ROOT / "eval" / "DIFFERENTIAL.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print("\n".join(md[:16 + len(by)]))
    print(f"{len(bad)} not agreeing; details in eval/DIFFERENTIAL.md")


if __name__ == "__main__":
    main()
