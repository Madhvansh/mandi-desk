"""The decision tools: plan_trucks (with both track records) and check_trip_quote.

Everything a reply may say is returned as a fact with its source lines, so the
model never does arithmetic and the service can verify every number it writes.
"""
from __future__ import annotations

import datetime as dt
import json
import math
import statistics as st
from typing import Optional

from . import solver
from .fmt import EPS, num, rs  # noqa: F401  (re-exported)
from .db import Store, norm

DEFAULT_COMMISSION = {"Onion": 4.0, "Tomato": 6.0, "Potato": 6.0}

ESTIMATE_SQL = """WITH cal AS (
  SELECT CAST(unnest(generate_series(CAST(? AS DATE), CAST(? AS DATE), INTERVAL 1 DAY)) AS DATE) AS t),
cand AS (SELECT unnest(CAST(? AS VARCHAR[])) AS mandi),
dl AS (SELECT mandi, d, price FROM daily WHERE mode = ? AND commodity = ? AND variety = ?),
g AS (SELECT cand.mandi, cal.t, dl.price FROM cand CROSS JOIN cal
      LEFT JOIN dl ON dl.mandi = cand.mandi AND dl.d = cal.t)
SELECT mandi, t,
  CAST(median(price) OVER w AS DOUBLE) AS median_est,
  count(price) OVER w AS reporting_days,
  CAST(last_value(price IGNORE NULLS) OVER w AS DOUBLE) AS latest_est,
  last_value(CASE WHEN price IS NOT NULL THEN t END IGNORE NULLS) OVER w AS latest_date,
  price AS actual
FROM g
WINDOW w AS (PARTITION BY mandi ORDER BY t
             RANGE BETWEEN INTERVAL {days} DAYS PRECEDING AND INTERVAL 1 DAY PRECEDING)
ORDER BY mandi, t"""


def dfmt(d: dt.date) -> str:
    return f"{d.day} {d.strftime('%b')} {d.year}"


class Facts:
    def __init__(self):
        self.items: list[dict] = []

    def add(self, label, value, unit, lines=(), entity=None, formula=None) -> str:
        fid = str(len(self.items) + 1)
        f = {"id": fid, "label": label, "value": num(value) if unit not in ("date", "text") else value, "unit": unit}
        if formula:
            f["formula"] = formula
        if lines:
            f["lines"] = sorted({int(x) for x in lines})
        if entity:
            f["entity"] = entity
        self.items.append(f)
        return fid


def null(reason: str, inputs: dict, **extra) -> dict:
    """No answer. The reason is a fact too, in the tool's own words, so a reply can cite it and the number check
    can hold every figure the reply takes from it to those words."""
    env = {"answer": None, "reason": reason, "facts": [], "rule": "", "assumptions": [],
           "inputs": inputs, "coverage": "", "excluded": []}
    env.update(extra)
    facts = list(env["facts"])
    why = {"id": str(len(facts) + 1), "label": "Why there is no answer (the tool's own words)",
           "value": reason, "unit": "text"}
    if env.get("lines_used"):          # the rows either side of the gap, and of the yards it names
        why["lines"] = list(env["lines_used"])
    facts.append(why)
    env["facts"] = facts
    return env


def nearest_reporting(s: Store, mandi: str, c: str, d_from=None, d_to=None, limit: int = 5) -> list:
    """Mandis that reported commodity c (between d_from and d_to when given), nearest to mandi by road first;
    mandis with no road distance come last, by name."""
    sql, params = "SELECT DISTINCT mandi FROM rows WHERE commodity = ? AND mandi <> ?", [c, mandi]
    if d_from is not None:
        sql, params = sql + " AND d BETWEEN ? AND ?", params + [d_from, d_to]
    return sorted((r[0] for r in s.q(sql, params)), key=lambda m: (s.km.get((mandi, m), float("inf")), m))[:limit]


def around_dates(s: Store, mandi: str, c: str, d_from, d_to) -> tuple:
    """(last day before d_from, first day after d_to) on which mandi reported any c; None where there is none."""
    return tuple(s.q("SELECT max(d) FILTER (WHERE d < ?), min(d) FILTER (WHERE d > ?) FROM rows "
                     "WHERE mandi = ? AND commodity = ?", [d_from, d_to, mandi, c])[0])


def around(s: Store, mandi: str, c: str, d_from, d_to) -> str:
    """'last report before: 4 Nov 2026, next after: 13 Nov 2026' for a mandi with no c rows in [d_from, d_to]."""
    near = around_dates(s, mandi, c, d_from, d_to)
    return ", ".join(f"{lab} {dfmt(d)}" for lab, d in zip(("last report before:", "next after:"), near) if d)


# ---------------------------------------------------------------- checking a "no" against the CSV
# A refusal has no rows to show, so it says how to count the rows it is about: one line anyone can run on
# data/prices.csv, with the number it prints. Fixed strings only (grep -F): the CSV's quoting and the brackets
# in mandi names need no escaping. tests/test_check_the_no.py holds the patterns to every mandi's real rows.
def raw_markets(s: Store, mandi: str) -> list:
    """The market names data/prices.csv itself uses for a mandi (the August renaming gave some mandis two)."""
    return [r[0] for r in s.q("SELECT DISTINCT market FROM markets WHERE mandi = ? ORDER BY 1", [mandi])]


def labels_for(s: Store, c: str, v: Optional[str], mode: str) -> Optional[list]:
    """The CSV variety labels that a plan's (variety, mode) reads, as the daily table groups them (Pole counts
    as Red). None when no variety was asked."""
    if not v:
        return None
    if mode == "raw":
        return [v]
    return [r[0] for r in s.q("SELECT DISTINCT r.variety FROM rows r LEFT JOIN variety_groups g USING (variety) "
                              "WHERE r.commodity = ? AND coalesce(g.grp, r.variety) = ? ORDER BY 1", [c, v])] or [v]


def _csv(v: str) -> str:
    """A value as data/prices.csv writes it: in double quotes when it holds a comma or a quote."""
    return '"' + v.replace('"', '""') + '"' if ("," in v or '"' in v) else v


def _sh(text: str) -> str:
    return "'" + text.replace("'", "'\\''") + "'"


def count_check(s: Store, mandi: str, c: str, labels: Optional[list] = None, d_from=None, d_to=None,
                counts: str = "") -> dict:
    """{'cmd': a grep line that counts mandi's c rows (labels, days) in data/prices.csv, 'prints': what it prints,
    'counts': what it counts in words}. The number comes from the raw prices table, every CSV line, so it is
    right even where rows exist but carry a quality flag (then 'note' says so)."""
    markets = raw_markets(s, mandi)
    pats = [f",{_csv(m)},{_csv(c)}," + (f"{_csv(v)}," if v else "") for m in markets for v in (labels or [None])]
    days = [d_from + dt.timedelta(days=i) for i in range((d_to - d_from).days + 1)] if d_from is not None else []
    cmd = ("grep -F " if days else "grep -c -F ") + " ".join(f"-e {_sh(p)}" for p in pats) + " data/prices.csv"
    sql = "SELECT count(*) FROM prices WHERE list_contains(?, market) AND commodity = ?"
    params: list = [markets, c]
    if labels:
        sql, params = sql + " AND list_contains(?, variety)", params + [labels]
    if days:
        cmd += " | grep -c -F " + " ".join(f"-e {_sh(',' + d.isoformat() + ',')}" for d in days)
        sql, params = sql + " AND arrival_date BETWEEN ? AND ?", params + [d_from, d_to]
    out = {"cmd": cmd, "prints": int(s.q(sql, params)[0][0]), "counts": counts}
    if out["prints"]:
        out["note"] = "those rows carry a quality flag, so they give no price"
    return out


def lines_on(s: Store, mandi: str, c: str, days, labels: Optional[list] = None) -> list:
    """CSV lines of mandi's c rows on the given days (only those labels, when given)."""
    days = [d for d in days if d is not None]
    if not days:
        return []
    sql, params = "SELECT line FROM rows WHERE mandi = ? AND commodity = ? AND list_contains(?, d)", [mandi, c, days]
    if labels:
        sql, params = sql + " AND list_contains(?, variety)", params + [labels]
    return [r[0] for r in s.q(sql + " ORDER BY line", params)]


def last_day(s: Store, mandi: str, c: str, labels: Optional[list], d_lo, d_hi):
    """The last day in [d_lo, d_hi] (d_lo None: open) on which mandi reported c (those labels, when given)."""
    sql, params = "SELECT max(d) FROM rows WHERE mandi = ? AND commodity = ? AND d <= ?", [mandi, c, d_hi]
    if d_lo is not None:
        sql, params = sql + " AND d >= ?", params + [d_lo]
    if labels:
        sql, params = sql + " AND list_contains(?, variety)", params + [labels]
    return s.q(sql, params)[0][0]


def too_few_days(s: Store, m: str, c: str, v: Optional[str], mode: str, n: int, days: int, min_days: int, as_of) -> str:
    """Why a yard is left out for too few reporting days, in words that stay true when it did report the produce
    under another label. Until 13 Dec this read "reported on 0 of 7 days" for a yard that had reported tomato on 6
    of the 7 days as Local while the plan read Other. The two labels are separate price series (where one yard
    uses both on a day, the prices differ), so the plan does not pool them; it says what the yard did report."""
    base = f"reported on {n} of {days} days, needs {min_days}"
    labels = labels_for(s, c, v, mode)
    if not labels:
        return base
    other = s.q("SELECT variety, count(DISTINCT d) FROM rows WHERE mandi = ? AND commodity = ? AND d >= ? AND d <= ? "
                "AND NOT list_contains(?, variety) GROUP BY 1 ORDER BY 2 DESC, 1",
                [m, c, as_of - dt.timedelta(days=days - 1), as_of, labels])
    if not other:
        return base
    said = ", ".join(f"{k} on {d} day{'s' if d != 1 else ''}" for k, d in other[:3])
    return (f"reported {v} {c} on {n} of {days} days, needs {min_days}; it reported {c} labelled {said}, a separate "
            f"price series (name that variety to plan with it)")


# ---------------------------------------------------------------- shared reading of the question
class Ctx:
    """Resolved commodity, variety mode, dates and costs for one call."""

    def __init__(self, s: Store, a: dict, tool: str):
        self.s, self.a, self.tool = s, a, tool
        self.assumptions: list[dict] = []
        self.resolved: dict = {}
        self.error: Optional[str] = None

    def fail(self, why: str):
        self.error = why
        return self

    def commodity(self):
        r = self.s.resolve_commodity(self.a["commodity"])
        if r.value is None:
            return self.fail(f"no commodity called '{self.a['commodity']}'; the data has "
                             + ", ".join(self.s.commodities))
        self.c = r.value
        if r.how != "exact":
            self.resolved["commodity"] = f"{self.a['commodity']} -> {r.value}"
        return self

    def mandi(self, key: str, need_coords: bool):
        r = self.s.resolve_mandi(self.a[key])
        if r.value is None:
            if r.how == "ambiguous":
                return self.fail(f"'{self.a[key]}' could be " + " or ".join(r.options) + ": which one?")
            return self.fail(f"no mandi called '{self.a[key]}' in the data")
        if need_coords and self.s.mandis[r.value]["lat"] is None:
            dist = self.s.mandis[r.value]["district"]
            near = sorted(m for m, v in self.s.mandis.items() if v["lat"] is not None and v["district"] == dist)[:5]
            covered = sorted({v["district"] for v in self.s.mandis.values() if v["lat"] is not None and v["district"]})
            tail = (f"mandis with distances in {dist}: " + ", ".join(near)) if near else (
                f"no mandi in {dist} district has road distances; the planner covers mandis in " + ", ".join(covered))
            return self.fail(f"{r.value} has no road distances in this dataset, so it cannot be an origin or a "
                             f"destination; " + tail)
        if r.how != "exact":
            self.resolved[key] = f"{self.a[key]} -> {r.value}"
            q = norm(str(self.a[key]))
            others = sorted(m for m in self.s.mandis if m != r.value and norm(m).split(" (")[0] == q)
            if others:
                self.assumptions.append({"about": "mandi name", "chose": f"'{self.a[key]}' read as {r.value}",
                                         "other": ", ".join(others) + " is a different yard; name it to use it"})
        setattr(self, key, r.value)
        return self

    def as_of(self, key="as_of"):
        last = self.s.last_date
        v = self.a.get(key)
        if v in (None, ""):
            self.d = last
            return self
        d = dt.date.fromisoformat(str(v))
        if d > last:
            self.assumptions.append({"about": "date", "chose": f"{dfmt(last)}, the last date in the data",
                                     "other": f"{dfmt(d)} is after the data ends"})
            d = last
        if d < self.s.first_date:
            return self.fail(f"the data starts on {dfmt(self.s.first_date)}")
        self.d = d
        return self

    def variety(self, mandis_for_default: list[str], d_from: dt.date, d_to: dt.date, home: Optional[str] = None):
        """home: the manager's own yard, for a plan. With no variety named, the plan reads the label that yard itself
        reported, because that is what the lot would sell as at home. Until 13 Dec the default was the label most
        reported in reach: for tomato at Mumbai that was Local, Mumbai had only Other, so the plan found no home
        price and sent the load 133.5 km for less than Mumbai's own price."""
        self.variety_note = None
        strict = bool(self.a.get("strict_variety"))
        v = self.a.get("variety")
        if v:
            r = self.s.resolve_variety(self.c, v)
            if r.value is None:
                return self.fail(f"no {self.c} variety called '{v}'; the data has "
                                 + ", ".join(self.s.varieties.get(self.c, [])))
            v = r.value
            if strict or (v in self.s.groups and self.s.groups[v] != v):
                self.mode, self.v = "raw", v           # an explicit member label (Pole) means only that label
            else:
                self.mode, self.v = "grp", self.s.groups.get(v, v)
        else:
            mode = "raw" if strict else "grp"
            rows = self.s.q("SELECT variety, count(*) FROM daily WHERE mode = ? AND commodity = ? AND d BETWEEN ? AND ? "
                            "AND list_contains(?, mandi) GROUP BY 1 ORDER BY 2 DESC, 1",
                            [mode, self.c, d_from, d_to, mandis_for_default])
            if not rows:
                return self.fail(f"no {self.c} prices in reach between {dfmt(d_from)} and {dfmt(d_to)}")
            top = rows[0][0]
            own = self.s.q("SELECT variety, count(DISTINCT d) FROM daily WHERE mode = ? AND commodity = ? AND d BETWEEN ? "
                           "AND ? AND mandi = ? GROUP BY 1 ORDER BY 2 DESC, 1", [mode, self.c, d_from, d_to, home]) if home else []
            if own and own[0][0] != top:
                v, n = own[0]
                n_days, in_reach, at_home = (d_to - d_from).days + 1, dict(rows), dict(own)
                self.mode, self.v = mode, v
                self.assumptions.append({"about": "variety", "chose": f"{v} (the {self.c} label {home} itself reported, "
                                         f"on {n} of the {n_days} days)",
                                         "other": f"{top} is the most reported label nearby; name it to plan with it"})
                self.variety_note = (
                    f"No variety was named. {home} itself reported {self.c} as {v} on {n} of the {n_days} days to "
                    f"{dfmt(d_to)} and " + (f"as {top} on {at_home[top]}" if top in at_home else f"never as {top}")
                    + f", so this plan reads {v}, the label of your own yard. {top} is the most reported label among the "
                    f"mandis in reach ({in_reach[top]} yard-days against {in_reach.get(v, 0)}). The two labels are priced "
                    f"apart; if your lot is {top}, say so.")
            else:
                self.mode, self.v = mode, top
                self.assumptions.append({"about": "variety", "chose": f"{self.v} (the most reported {self.c} variety "
                                         f"in reach in the window)", "other": "name a variety to change it"})
        if self.mode == "grp" and self.v == "Red":
            self.assumptions.append({"about": "Pole", "chose": "rows labelled Pole count as Red ("
                                     "the same committee labels the same crop Pole at one yard and Red at another)",
                                     "other": "set strict_variety to use only rows labelled Red"})
        return self

    def costs(self):
        a = self.a
        self.handling = float(a.get("handling_rs_per_qtl", 7.0))
        cp = a.get("commission_pct")
        self.comm = float(DEFAULT_COMMISSION.get(self.c, 6.0) if cp is None else cp)
        self.seller_pays = bool(a.get("commission_paid_by_seller", False))
        self.factor = (1 - self.comm / 100) if self.seller_pays else 1.0
        if not self.seller_pays:
            self.assumptions.append({"about": "commission", "chose": f"{num(self.comm)}% commission paid by the buyer "
                                     "(Maharashtra directed in 2016 that commission be recovered from buyers)",
                                     "other": "set commission_paid_by_seller if your yard deducts it"})
        return self

    def net(self, price: float) -> float:
        return price * self.factor - self.handling


def estimates(s: Store, c: str, v: str, mode: str, mandis: list[str], t_from: dt.date, t_to: dt.date, days: int):
    """{(mandi, t): {...}} estimate of the price on t from the `days` days before t, plus the actual price on t."""
    sql = ESTIMATE_SQL.format(days=int(days))
    params = [t_from, t_to, mandis, mode, c, v]
    out = {}
    for mandi, t, med, nrep, latest, ldate, actual in s.q(sql, params):
        out[(mandi, t)] = {"median": med, "reporting_days": int(nrep), "latest": latest,
                           "latest_date": ldate, "actual": actual}
    return out, sql, params


# ---------------------------------------------------------------- plan_trucks
def plan_trucks(s: Store, a: dict) -> dict:
    """The plan, and when the variety was taken from the manager's own yard against the label most reported nearby,
    that choice as a last fact in the tool's own words, so the reply says it before anyone books a truck."""
    box: dict = {}
    env = _plan_trucks(s, a, box)
    note = box.get("variety_note")
    if note and env.get("answer") is not None:
        env["answer"]["variety_note"] = note
        env["facts"] = list(env["facts"]) + [{"id": str(len(env["facts"]) + 1), "unit": "text", "value": note,
                                              "label": "How the variety was chosen (the tool's own words)"}]
    return env


def _plan_trucks(s: Store, a: dict, box: dict) -> dict:
    inputs = dict(a)
    x = Ctx(s, a, "plan_trucks").commodity()
    if not x.error:
        x.mandi("origin", need_coords=True)
    if not x.error:
        x.as_of()
    if x.error:
        return null(x.error, inputs)
    origin, as_of = x.origin, x.d
    days = int(a.get("days", 7))
    min_days = int(a.get("min_reporting_days", 4))
    cap_q = num(float(a.get("truck_capacity_qtl", 70)))
    q_total = num(float(a["quantity_qtl"]))
    per_km = float(a.get("truck_cost_rs_per_km", 80.0))
    max_km = float(a.get("max_km", 150.0))
    cap = a.get("max_trucks_per_mandi")
    cap = None if cap in (None, 0, "") else int(cap)
    home_km = float(a.get("home_km", 0.0))
    estimator = a.get("estimator", "latest")
    close_call = float(a.get("close_call_rs_per_qtl", 10.0))
    track_days = int(a.get("track_days", 60))
    k_rule = a.get("min_winning_days")
    k_rule = None if k_rule in (None, 0, "") else int(k_rule)
    w_from, w_to = as_of - dt.timedelta(days=days - 1), as_of

    # reach: mandis with coordinates within max_km by road (origin at home_km)
    reach, excluded = [origin], []
    for m, info in s.mandis.items():
        if m == origin or info["lat"] is None:
            continue
        k = s.km.get((origin, m))
        if k is None:
            continue
        if k <= EPS:
            excluded.append({"mandi": m, "reason": "same town, road distance unknown; give a trip cost "
                                                   "(check_trip_quote) to include it"})
        elif k <= max_km:
            reach.append(m)
    reach[1:] = sorted(reach[1:], key=lambda m: (s.km[(origin, m)], m))     # nearest first, one order every run
    n_far = sum(1 for m, i in s.mandis.items() if i["lat"] is not None and m != origin
                and s.km.get((origin, m), 0) > max_km)
    x.variety(reach, w_from, w_to, home=origin)
    box["variety_note"] = x.variety_note
    if x.error:
        return null(x.error, inputs)
    x.costs()
    c, v, mode = x.c, x.v, x.mode
    km = {m: (home_km if m == origin else s.km[(origin, m)]) for m in reach}

    est, sql, params = estimates(s, c, v, mode, reach, as_of - dt.timedelta(days=track_days + days),
                                 as_of + dt.timedelta(days=1), days)
    ser = s.series(c, v, mode, reach, as_of - dt.timedelta(days=track_days + days), as_of)
    t_plan = as_of + dt.timedelta(days=1)

    def pick_price(m, t):
        e = est.get((m, t))
        if not e or e["reporting_days"] == 0:
            return None
        return e["latest"] if estimator == "latest" else e["median"]

    home_e = est.get((origin, t_plan))
    if not home_e or home_e["reporting_days"] == 0:
        return _plan_without_home(s, x, inputs, origin, as_of, reach, excluded, n_far, km, est, ser, sql, params,
                                  t_plan, pick_price, days, min_days, cap_q, q_total, per_km, max_km, cap, estimator,
                                  close_call, k_rule, w_from, w_to)
    if home_e["reporting_days"] < min_days:      # home needs one report, the others min_days: say so when it matters
        n_home = home_e["reporting_days"]
        x.assumptions.append({"about": "home price", "chose": f"{origin} reported on {n_home} of the {days} days; its "
                              f"latest price is used (the {min_days}-day minimum applies to the other mandis only)",
                              "other": "set days to widen the window"})
    cands = [origin]
    for m in reach[1:]:
        e = est.get((m, t_plan))
        n = e["reporting_days"] if e else 0
        if n < min_days:
            excluded.append({"mandi": m, "reason": too_few_days(s, m, c, v, mode, n, days, min_days, as_of)})
        else:
            cands.append(m)
    exp = {m: pick_price(m, t_plan) for m in cands}
    p = {m: x.net(exp[m]) for m in cands}
    loads = solver.split_loads(q_total, cap_q)

    def matched(m, q, d_from, d_to):
        """(wins, days, rooms): days both reported in [d_from, d_to] where q there beat q at home by more than the extra trip."""
        trip = per_km * (km[m] - home_km)
        rooms, wins = [], 0
        dd = d_from
        while dd <= d_to:
            a_ = ser.get(m, {}).get(dd)
            h_ = ser.get(origin, {}).get(dd)
            if a_ and h_:
                room = q * (x.net(a_[0]) - x.net(h_[0]))
                rooms.append((dd, room, a_[1], h_[1]))
                wins += room - trip > EPS
            dd += dt.timedelta(days=1)
        return wins, len(rooms), rooms

    def value_fn(prices, k=None, d_from=None, d_to=None, wins_cache=None):
        def value(m, q):
            if m not in prices:
                return None
            if k is not None and m != origin:
                key = (m, q)
                if key not in wins_cache:
                    wins_cache[key] = matched(m, q, d_from, d_to)[0]
                if wins_cache[key] < k:
                    return None
            return q * prices[m] - per_km * km[m]
        return value

    cache: dict = {}
    value = value_fn(p, k_rule, w_from, w_to, cache)
    sol = solver.solve_all(loads, value, cands, origin, cap, km)
    if sol is None:
        return null("no plan satisfies the rules; relax min_winning_days or the cap", inputs)
    best = sol.best
    free = solver.solve_all(loads, value_fn(p, k_rule, w_from, w_to, cache), cands, origin, None, km).best
    no_rule = (solver.solve_all(loads, value_fn(p), cands, origin, cap, km).best if k_rule else None)
    home_total = sum(value(origin, q) for q in loads)

    # invariants (Astra review): checked before anything is returned
    assert abs(sum(loads) - q_total) < EPS
    assert abs(best.total - sum(value(m, q) for m, q in zip(best.assign, loads))) < 1e-4
    cap_cost = free.total - best.total
    assert cap_cost >= -1e-4, "the cap cannot make the plan better"
    rule_cost = (no_rule.total - best.total) if no_rule else None

    f = Facts()
    ids = {}
    ids["qty"] = f.add("Quantity to sell", q_total, "qtl")
    f.add("Truck capacity", cap_q, "qtl")
    f.add("Truck cost per km (one way, loaded)", per_km, "rs_per_km")
    f.add("Distance limit", max_km, "km")
    if cap is not None:
        f.add("Most trucks per outside mandi", cap, "count")
    if k_rule:
        f.add("Your rule: a trip must have beaten home on at least this many days", k_rule, "days")
    f.add("Window start", w_from.isoformat(), "date")
    f.add("Window end (last date used)", w_to.isoformat(), "date")
    f.add("Mandis compared", len(cands), "count")
    f.add("Mandis excluded", len(excluded), "count")

    trucks = []
    by_mandi: dict = {}
    for i, (m, q) in enumerate(zip(best.assign, loads), start=1):
        by_mandi.setdefault(m, 0)
        by_mandi[m] += q
        e = est[(m, t_plan)]
        ld = e["latest_date"]
        lines_latest = ser[m][ld][1] if ld in ser.get(m, {}) else []
        win_lines = [ln for dd, val in ser.get(m, {}).items() if w_from <= dd <= w_to for ln in val[1]]
        trip = per_km * km[m]
        t = {"truck": i, "mandi": m, "qtl": num(q), "road_km": num(km[m]), "expected_price": num(exp[m]),
             "latest_price": num(e["latest"]), "latest_date": ld.isoformat() if ld else None,
             "net_per_qtl": num(p[m]), "trip_cost_rs": num(trip), "load_value_rs": num(value(m, q))}
        lab = f"Truck {i}: {num(q)} qtl to {m}" if m != origin else f"Truck {i}: {num(q)} qtl sold at {origin} (home)"
        t["fact_qtl"] = f.add(lab, q, "qtl", entity=m)
        if m != origin:
            t["fact_km"] = f.add(f"Truck {i}: road distance {origin} to {m}", km[m], "km", entity=m)
        t["fact_expected"] = f.add(f"Truck {i}: expected price at {m} ({estimator}"
                                   + (f", reported {dfmt(ld)}" if estimator == "latest" and ld else "") + ")",
                                   exp[m], "rs_per_qtl", lines=lines_latest if estimator == "latest" else win_lines,
                                   entity=m)
        t["fact_net"] = f.add(f"Truck {i}: net per quintal at {m}", p[m], "rs_per_qtl", entity=m,
                              formula=(f"{num(exp[m])} × {num(x.factor)} − {num(x.handling)}" if x.seller_pays
                                       else f"{num(exp[m])} − {num(x.handling)} handling (commission paid by the buyer)"))
        if m != origin:
            t["fact_trip"] = f.add(f"Truck {i}: trip cost to {m}", trip, "rs", entity=m,
                                   formula=f"{num(per_km)} × {num(km[m])} km")
        t["fact_value"] = f.add(f"Truck {i}: load value at {m}", value(m, q), "rs", entity=m,
                                formula=f"{num(q)} × {num(p[m])}" + (f" − {num(trip)}" if m != origin else ""))
        if m != origin:
            extra = per_km * (km[m] - home_km)
            be = math.ceil(extra / q - 1e-9)
            t["break_even_rs_per_qtl"] = be
            t["fact_break_even"] = f.add(f"Truck {i}: {m} must pay at least this much more per quintal than "
                                         f"{origin} to cover the trip", be, "rs_per_qtl", entity=[m, origin],
                                         formula=f"ceil({num(extra)} ÷ {num(q)})")
            wins, n_m, rooms = matched(m, q, w_from, w_to)
            t["matched_wins"], t["matched_days"] = wins, n_m
            mlines = [ln for _, _, la, lh in rooms for ln in la + lh]
            t["fact_wins"] = f.add(f"Truck {i}: days in the window {m} beat {origin} by more than the trip "
                                   f"(both reported)", wins, "days", lines=mlines, entity=[m, origin])
            t["fact_matched"] = f.add(f"Truck {i}: days in the window both {m} and {origin} reported",
                                      n_m, "days", lines=mlines, entity=[m, origin])
        trucks.append(t)

    ids["total"] = f.add("Plan total (value of all loads)", best.total, "rs", entity="plan",
                         formula=" + ".join(rs(value(m, q)) for m, q in zip(best.assign, loads)))
    ids["home"] = f.add(f"Selling all {q_total} qtl at {origin}", home_total, "rs", entity="plan",
                        formula=f"{q_total} × {num(p[origin])}")
    ids["gain"] = f.add("Gain over selling everything at home", best.total - home_total, "rs", entity="plan")
    if cap is not None:
        ids["cap_cost"] = f.add("What the per-mandi limit costs (best plan without the limit minus this plan)",
                                cap_cost, "rs", entity="plan")
    if k_rule:
        f.add("What your winning-days rule costs (best plan without it minus this plan)", rule_cost, "rs",
              entity="plan")

    # distance to next best, close calls, and how far each away price can fall before the plan changes
    nb = []
    for m, q_m in by_mandi.items():
        others = [n for n in cands if n != m]
        alt = solver.solve_all(loads, value, others, origin, cap, km) if others else None
        if alt is None or (m == origin and not others):
            gap = None
        else:
            gap = (best.total - alt.best.total) / q_m
        item = {"mandi": m, "qtl": num(q_m), "gap_rs_per_qtl": num(gap) if gap is not None else None,
                "close_call": (gap is not None and gap < close_call)}
        if gap is not None:
            lab = (f"Keeping {num(q_m)} qtl at {origin} is ahead of the next best plan by" if m == origin else
                   f"{m} is ahead of the next best plan without it by")
            item["fact_gap"] = f.add(lab, gap, "rs_per_qtl", entity=m)
        if m != origin:
            dm = solver.drop_margin(loads, value, cands, origin, cap, km, m)
            if dm is not None:
                dm = dm / x.factor                # the solver works in net per quintal; the manager sees prices
            item["drop_margin_rs_per_qtl"] = num(dm) if dm is not None else None
            if dm is not None:
                item["fact_margin"] = f.add(f"{m}'s price could fall by this much per quintal before the plan "
                                            f"sends less there", dm, "rs_per_qtl", entity=m,
                                            formula=(f"net margin ÷ {num(x.factor)} (seller pays commission)"
                                                     if x.seller_pays else None))
        nb.append(item)
    close = [n["mandi"] for n in nb if n["close_call"]]
    runner = None
    if sol.runner_up is not None:
        r = sol.runner_up
        runner = {"plan": [{"mandi": m, "qtl": num(q)} for m, q in zip(r.assign, loads)], "total_rs": num(r.total),
                  "gap_rs": num(best.total - r.total)}
        runner["fact_gap"] = f.add("The second-best plan is worse by", best.total - r.total, "rs", entity="plan")
    f.add("Remainder placements compared (full loads are identical, so the best slots are exact)",
          sol.placements_tried, "count")

    # track records
    tr = track_record(x, s, origin, reach, km, est, ser, as_of, track_days, days, min_days, per_km, cap_q,
                      home_km, estimator, close_call, excluded_far=None, k_rule=k_rule)
    tr_ids = {}
    f.add("Track record window (days replayed back from the last date)", track_days, "days")
    f.add("Close-call line: a gain under this per quintal counts as not ahead", close_call, "rs_per_qtl")
    tr_ids["days"] = f.add(f"Track record: decision days in the {track_days} days to {dfmt(as_of)} "
                           f"({origin} reported {v})", tr["decision_days"], "days")
    for key, lab in (("skipped", "skipped, no earlier home price"), ("stayed_home", "stayed home"),
                     ("won", f"went and beat home by more than ₹{num(close_call)}/qtl"),
                     ("not_ahead", f"went, not ahead by ₹{num(close_call)}/qtl"),
                     ("no_report", "went to a mandi that did not report that day")):
        tr_ids[key] = f.add(f"Track record (one full truck): {lab}", tr[key], "days")
    tr_ids["went"] = f.add("Track record (one full truck): days it went to another mandi (beat home, not ahead, "
                           "or no report)", tr["won"] + tr["not_ahead"] + tr["no_report"], "days")
    if tr["mean_gain"] is not None:
        tr_ids["mean"] = f.add("Track record (one full truck): mean gain over selling at home", tr["mean_gain"],
                               "rs_per_qtl")
    fp = plan_replay(x, s, origin, cands_fn=None, reach=reach, km=km, est=est, ser=ser, as_of=as_of,
                     track_days=track_days, days=days, min_days=min_days, per_km=per_km, cap=cap, cap_q=cap_q,
                     home_km=home_km, q_total=q_total, estimator=estimator, close_call=close_call, k_rule=k_rule)
    fp_ids = {}
    fp_ids["days"] = f.add(f"Track record (this full plan, all {len(loads)} loads): days replayed", fp["days"], "days")
    fp_ids["won"] = f.add("Track record (full plan): days it beat selling everything at home by more than "
                          f"₹{num(close_call)}/qtl", fp["won"], "days")
    fp_ids["not_ahead"] = f.add("Track record (full plan): days it went and was not ahead by more than "
                                f"₹{num(close_call)}/qtl", fp["not_ahead"], "days")
    fp_ids["stayed_home"] = f.add("Track record (full plan): days it kept everything at home", fp["stayed_home"], "days")
    fp_ids["went"] = f.add("Track record (full plan): days it sent at least one truck away",
                           fp["days"] - fp["stayed_home"], "days")
    fp_ids["no_report"] = f.add("Track record (full plan): days a destination did not report", fp["no_report"], "days")
    fp_ids["total"] = f.add("Track record (full plan): total gain over selling everything at home, on days with "
                            "reports", fp["total_gain_rs"], "rs")
    # several loads to one mandi (home takes any number): stated here, or the reply adds them up itself
    # ("the remaining 90 qtl stay at Lasalgaon", from 70 + 20, in an eval run)
    for m, q in by_mandi.items():
        n_loads = sum(1 for mm in best.assign if mm == m)
        if n_loads > 1:
            where = f"sold at {origin} (home)" if m == origin else f"to {m}"
            f.add(f"Quintals {where}, all {n_loads} loads together", q, "qtl", entity=m)
            f.add(f"Value of the {n_loads} loads {where} together",
                  sum(value(mm, qq) for mm, qq in zip(best.assign, loads) if mm == m), "rs", entity=m)

    excl_rows = s.excluded_rows(c, reach, w_from, w_to)
    excluded_out = excluded + [{"line": r["line"], "mandi": r["mandi"], "reason": r["reason"]} for r in excl_rows]
    if n_far:
        excluded_out.append({"mandi": f"{n_far} mandis", "reason": f"further than {num(max_km)} km by road"})

    pole_mandis = sorted({m for m in by_mandi for dd, val in ser.get(m, {}).items()
                          if w_from <= dd <= w_to and "Pole" in val[2]})
    if pole_mandis and mode == "grp":
        x.assumptions.append({"about": "labels used", "chose": "rows labelled Pole were used at " + ", ".join(pole_mandis),
                              "other": "set strict_variety to drop them"})
    x.assumptions += [
        {"about": "tomorrow", "chose": f"the next trading day after {dfmt(as_of)}, the last date used",
         "other": "set as_of to plan from another day"},
        {"about": "estimate", "chose": ("the latest report in the window" if estimator == "latest" else
                                        f"the median of the {days}-day window"),
         "other": "estimator=median (the latest price is used because no other estimate beat it on held-out months: eval/estimators/)"},
        {"about": "prices", "chose": "modal prices are history, not offers; confirm a rate before sending a truck",
         "other": ""},
        {"about": "track record", "chose": "the first track record replays one full truck; the second replays this "
         "whole plan; neither is a forecast", "other": ""},
    ]
    rule_txt = (f"Each load goes where it earns most after transport: load value = quantity × (expected price"
                + (f" × {num(x.factor)}" if x.seller_pays else "") + f" − ₹{num(x.handling)} handling) − ₹{num(per_km)} × road km. "
                + (f"At most {cap} truck{'s' if cap != 1 else ''} per outside mandi; " if cap else "")
                + f"{origin} takes any number. Mandis within {num(max_km)} km that reported on at least {min_days} of the "
                  f"{days} days to {dfmt(as_of)}.")
    lines_used = sorted({ln for m in cands for dd, val in ser.get(m, {}).items() if w_from <= dd <= w_to for ln in val[1]})
    def latest_of(m):
        ld = est[(m, t_plan)]["latest_date"]
        return (ld.isoformat() if ld else None), (ser[m][ld][1] if ld and ld in ser.get(m, {}) else [])

    answer = {"plan": [{"mandi": t["mandi"], "qtl": t["qtl"]} for t in trucks], "trucks": trucks,
              "plan_total_rs": num(best.total), "home_total_rs": num(home_total), "gain_rs": num(best.total - home_total),
              "cap_cost_rs": num(cap_cost) if cap is not None else None,
              "rule_cost_rs": num(rule_cost) if rule_cost is not None else None,
              "next_best": nb, "close_calls": close, "runner_up": runner,
              "track_record": tr, "plan_replay": fp,
              "fact_ids": {**ids, **{f"tr_{k}": v for k, v in tr_ids.items()},
                           **{f"fp_{k}": v for k, v in fp_ids.items()}},
              "candidates": [{"mandi": m, "road_km": num(km[m]), "expected_price": num(exp[m]),
                              "net_per_qtl": num(p[m]), "latest_date": latest_of(m)[0],
                              "latest_lines": latest_of(m)[1]} for m in cands]}
    return {
        "answer": answer, "facts": f.items, "rule": rule_txt, "assumptions": x.assumptions,
        "inputs": {**inputs, "commodity": c, "variety": v, "origin": origin, "as_of": as_of.isoformat(),
                   "estimator": estimator, "days": days, "min_reporting_days": min_days, "truck_capacity_qtl": cap_q,
                   "truck_cost_rs_per_km": per_km, "max_km": max_km, "max_trucks_per_mandi": cap,
                   "commission_pct": x.comm, "commission_paid_by_seller": x.seller_pays,
                   "handling_rs_per_qtl": x.handling, "track_days": track_days, "home_km": home_km,
                   "close_call_rs_per_qtl": close_call, "min_winning_days": k_rule},
        "resolved": x.resolved,
        "coverage": f"data runs {dfmt(s.first_date)} to {dfmt(s.last_date)}; the window used is {dfmt(w_from)} to {dfmt(w_to)}",
        "excluded": excluded_out, "sql": sql, "params": [str(p_) for p_ in params], "rows_used": len(lines_used),
        "lines_used": lines_used,
        "check": "python checker/check_answer.py plan_trucks --json " + json.dumps(
            {"commodity": c, "origin": origin, "quantity_qtl": q_total, "variety": v, "strict_variety": mode == "raw",
             "truck_capacity_qtl": cap_q, "max_trucks_per_mandi": cap, "max_km": max_km, "as_of": as_of.isoformat(),
             "estimator": estimator}, ensure_ascii=False),
    }


def _plan_without_home(s, x, inputs, origin, as_of, reach, excluded, n_far, km, est, ser, sql, params, t_plan,
                       pick_price, days, min_days, cap_q, q_total, per_km, max_km, cap, estimator, close_call, k_rule,
                       w_from, w_to) -> dict:
    """Decision D8. The home mandi has no price: it never trades this produce, or it did not report in the window
    (Lasalgaon reported nothing from 5 to 12 Nov, the gap around Diwali). Selling at home cannot be priced, so it is not an option: the
    loads go to the mandis in reach that have a price, the trucks still start from home, and the answer says
    there is no gain over home and no track record against home. It never picks another home."""
    c, v = x.c, x.v
    labels, win_from = labels_for(s, c, v, x.mode), as_of - dt.timedelta(days=days - 1)
    if not s.q("SELECT count(*) FROM rows WHERE mandi = ? AND commodity = ?", [origin, c])[0][0]:
        what = f"{origin} reports no {c} at all in this data"
        home_fact = (f"Rows of {c} that {origin} has in this data", 0, "count")
        check, home_lines = count_check(s, origin, c, counts=f"{origin}'s {c} rows in the whole file"), []
    else:
        last = s.q("SELECT max(d) FROM rows WHERE mandi = ? AND commodity = ? AND d <= ?", [origin, c, as_of])[0][0]
        what = (f"{origin} has no {v} {c} price in the {days} days to {dfmt(as_of)}"
                + (f" (its last {c} report before then: {dfmt(last)})" if last else ""))
        home_fact = (f"Days in the {days} days to {dfmt(as_of)} that {origin} reported {v} {c}", 0, "days")
        check = count_check(s, origin, c, labels, win_from, as_of,
                            f"{origin}'s {v} {c} rows from {dfmt(win_from)} to {dfmt(as_of)}")
        home_lines = lines_on(s, origin, c, [last])

    def no(reason, yards=()):
        """A refusal with its check: home's count in the window, home's last report, the latest row of each yard."""
        ev = home_lines + [ln for m in yards for ln in lines_on(s, m, c, [last_day(s, m, c, labels, win_from, as_of)], labels)]
        return null(reason, inputs, checks=[check], lines_used=ev)

    if k_rule:
        return no(what + "; your winning-days rule compares each trip with selling at home, so it cannot be "
                  "tested; ask again without min_winning_days")
    cands = []
    for m in reach[1:]:
        e = est.get((m, t_plan))
        n = e["reporting_days"] if e else 0
        if n < min_days:
            excluded.append({"mandi": m, "reason": too_few_days(s, m, c, v, x.mode, n, days, min_days, as_of)})
        else:
            cands.append(m)
    if not cands:
        seen = sorted(((est[(m, t_plan)]["reporting_days"], m) for m in reach[1:]
                       if est.get((m, t_plan)) and est[(m, t_plan)]["reporting_days"] > 0), key=lambda r: (-r[0], km[r[1]]))
        most = ", ".join(f"{m} {n} of {days} days" for n, m in seen[:5])
        return no(what + f", and no other mandi within {num(max_km)} km reported on at least {min_days} of the "
                  f"{days} days, so there is no price to plan with"
                  + (f" (the most reports: {most}; set min_reporting_days to {seen[0][0]} to plan from those)"
                     if seen else ""), [m for _, m in seen[:5]])
    exp = {m: pick_price(m, t_plan) for m in cands}
    p = {m: x.net(exp[m]) for m in cands}
    loads = solver.split_loads(q_total, cap_q)

    def value(m, q):
        return q * p[m] - per_km * km[m] if m in p else None

    sol = solver.solve_all(loads, value, cands, origin, cap, km)
    if sol is None:
        return no(what + f", so selling at home is not an option, and the {len(cands)} other "
                  f"mandi{'s' if len(cands) != 1 else ''} in reach with a price cannot take {len(loads)} loads at "
                  f"most {cap} per mandi; raise max_trucks_per_mandi or max_km", cands)
    best = sol.best
    free = solver.solve_all(loads, value, cands, origin, None, km).best
    cap_cost = free.total - best.total
    assert abs(sum(loads) - q_total) < EPS
    assert abs(best.total - sum(value(m, q) for m, q in zip(best.assign, loads))) < 1e-4
    assert cap_cost >= -1e-4, "the cap cannot make the plan better"
    assert origin not in best.assign

    f = Facts()
    ids = {"qty": f.add("Quantity to sell", q_total, "qtl")}
    f.add("Truck capacity", cap_q, "qtl")
    f.add("Truck cost per km (one way, loaded)", per_km, "rs_per_km")
    f.add("Distance limit", max_km, "km")
    if cap is not None:
        f.add("Most trucks per mandi", cap, "count")
    f.add("Window start", w_from.isoformat(), "date")
    f.add("Window end (last date used)", w_to.isoformat(), "date")
    ids["home_none"] = f.add(*home_fact, entity=origin)
    f.add("Mandis compared", len(cands), "count")
    f.add("Mandis excluded", len(excluded), "count")
    trucks = []
    by_mandi: dict = {}
    for i, (m, q) in enumerate(zip(best.assign, loads), start=1):
        by_mandi[m] = by_mandi.get(m, 0) + q
        e = est[(m, t_plan)]
        ld = e["latest_date"]
        lines_latest = ser[m][ld][1] if ld in ser.get(m, {}) else []
        win_lines = [ln for dd, val in ser.get(m, {}).items() if w_from <= dd <= w_to for ln in val[1]]
        trip = per_km * km[m]
        t = {"truck": i, "mandi": m, "qtl": num(q), "road_km": num(km[m]), "expected_price": num(exp[m]),
             "latest_price": num(e["latest"]), "latest_date": ld.isoformat() if ld else None,
             "net_per_qtl": num(p[m]), "trip_cost_rs": num(trip), "load_value_rs": num(value(m, q))}
        t["fact_qtl"] = f.add(f"Truck {i}: {num(q)} qtl to {m}", q, "qtl", entity=m)
        t["fact_km"] = f.add(f"Truck {i}: road distance {origin} to {m}", km[m], "km", entity=m)
        t["fact_expected"] = f.add(f"Truck {i}: expected price at {m} ({estimator}"
                                   + (f", reported {dfmt(ld)}" if estimator == "latest" and ld else "") + ")",
                                   exp[m], "rs_per_qtl", lines=lines_latest if estimator == "latest" else win_lines,
                                   entity=m)
        t["fact_net"] = f.add(f"Truck {i}: net per quintal at {m}", p[m], "rs_per_qtl", entity=m,
                              formula=(f"{num(exp[m])} × {num(x.factor)} − {num(x.handling)}" if x.seller_pays
                                       else f"{num(exp[m])} − {num(x.handling)} handling (commission paid by the buyer)"))
        t["fact_trip"] = f.add(f"Truck {i}: trip cost to {m}", trip, "rs", entity=m,
                               formula=f"{num(per_km)} × {num(km[m])} km")
        t["fact_value"] = f.add(f"Truck {i}: load value at {m}", value(m, q), "rs", entity=m,
                                formula=f"{num(q)} × {num(p[m])} − {num(trip)}")
        trucks.append(t)
    ids["total"] = f.add("Plan total (value of all loads)", best.total, "rs", entity="plan",
                         formula=" + ".join(rs(value(m, q)) for m, q in zip(best.assign, loads)))
    if cap is not None:
        ids["cap_cost"] = f.add("What the per-mandi limit costs (best plan without the limit minus this plan)",
                                cap_cost, "rs", entity="plan")
    nb = []
    for m, q_m in by_mandi.items():
        others = [n for n in cands if n != m]
        alt = solver.solve_all(loads, value, others, origin, cap, km) if others else None
        gap = (best.total - alt.best.total) / q_m if alt is not None else None
        item = {"mandi": m, "qtl": num(q_m), "gap_rs_per_qtl": num(gap) if gap is not None else None,
                "close_call": gap is not None and gap < close_call}
        if gap is not None:
            item["fact_gap"] = f.add(f"{m} is ahead of the next best plan without it by", gap, "rs_per_qtl", entity=m)
        dm = solver.drop_margin(loads, value, cands, origin, cap, km, m)
        if dm is not None:
            dm = dm / x.factor                    # the solver works in net per quintal; the manager sees prices
            item["fact_margin"] = f.add(f"{m}'s price could fall by this much per quintal before the plan sends "
                                        f"less there", dm, "rs_per_qtl", entity=m)
        item["drop_margin_rs_per_qtl"] = num(dm) if dm is not None else None
        nb.append(item)
    runner = None
    if sol.runner_up is not None:
        r = sol.runner_up
        runner = {"plan": [{"mandi": m, "qtl": num(q)} for m, q in zip(r.assign, loads)], "total_rs": num(r.total),
                  "gap_rs": num(best.total - r.total)}
        runner["fact_gap"] = f.add("The second-best plan is worse by", best.total - r.total, "rs", entity="plan")
    f.add("Remainder placements compared (full loads are identical, so the best slots are exact)",
          sol.placements_tried, "count")

    excl_rows = s.excluded_rows(c, reach, w_from, w_to)
    excluded_out = excluded + [{"line": r["line"], "mandi": r["mandi"], "reason": r["reason"]} for r in excl_rows]
    if n_far:
        excluded_out.append({"mandi": f"{n_far} mandis", "reason": f"further than {num(max_km)} km by road"})
    no_home = (what + f"; selling at {origin} is not an option in this plan, so there is no gain over selling at home "
               "and no track record against home")
    x.assumptions += [
        {"about": "home", "chose": no_home, "other": "set as_of to a day the home mandi reported, to compare with home"},
        {"about": "tomorrow", "chose": f"the next trading day after {dfmt(as_of)}, the last date used",
         "other": "set as_of to plan from another day"},
        {"about": "estimate", "chose": ("the latest report in the window" if estimator == "latest" else
                                        f"the median of the {days}-day window"),
         "other": "estimator=median (the latest price is used because no other estimate beat it on held-out months: eval/estimators/)"},
        {"about": "prices", "chose": "modal prices are history, not offers; confirm a rate before sending a truck",
         "other": ""},
    ]
    rule_txt = (f"Each load goes where it earns most after transport: load value = quantity × (expected price"
                + (f" × {num(x.factor)}" if x.seller_pays else "") + f" − ₹{num(x.handling)} handling) − ₹{num(per_km)} × road km. "
                + (f"At most {cap} truck{'s' if cap != 1 else ''} per mandi. " if cap else "")
                + f"{origin} has no price, so every load leaves home. Mandis within {num(max_km)} km that reported "
                  f"on at least {min_days} of the {days} days to {dfmt(as_of)}.")
    lines_used = sorted({ln for m in cands for dd, val in ser.get(m, {}).items() if w_from <= dd <= w_to for ln in val[1]})

    def latest_of(m):
        ld = est[(m, t_plan)]["latest_date"]
        return (ld.isoformat() if ld else None), (ser[m][ld][1] if ld and ld in ser.get(m, {}) else [])

    answer = {"plan": [{"mandi": t["mandi"], "qtl": t["qtl"]} for t in trucks], "trucks": trucks,
              "plan_total_rs": num(best.total), "home_total_rs": None, "gain_rs": None, "no_home_price": no_home,
              "cap_cost_rs": num(cap_cost) if cap is not None else None, "rule_cost_rs": None,
              "next_best": nb, "close_calls": [n["mandi"] for n in nb if n["close_call"]], "runner_up": runner,
              "track_record": None, "plan_replay": None, "fact_ids": ids,
              "candidates": [{"mandi": m, "road_km": num(km[m]), "expected_price": num(exp[m]),
                              "net_per_qtl": num(p[m]), "latest_date": latest_of(m)[0],
                              "latest_lines": latest_of(m)[1]} for m in cands]}
    return {
        "answer": answer, "facts": f.items, "rule": rule_txt, "assumptions": x.assumptions,
        "inputs": {**inputs, "commodity": c, "variety": v, "origin": origin, "as_of": as_of.isoformat(),
                   "estimator": estimator, "days": days, "min_reporting_days": min_days, "truck_capacity_qtl": cap_q,
                   "truck_cost_rs_per_km": per_km, "max_km": max_km, "max_trucks_per_mandi": cap,
                   "commission_pct": x.comm, "commission_paid_by_seller": x.seller_pays,
                   "handling_rs_per_qtl": x.handling, "close_call_rs_per_qtl": close_call},
        "resolved": x.resolved,
        "coverage": f"data runs {dfmt(s.first_date)} to {dfmt(s.last_date)}; the window used is {dfmt(w_from)} to {dfmt(w_to)}",
        "excluded": excluded_out, "sql": sql, "params": [str(p_) for p_ in params], "rows_used": len(lines_used),
        "lines_used": lines_used,
    }


def _day_candidates(est, reach, origin, t, min_days):
    cands = []
    for m in reach:
        e = est.get((m, t))
        n = e["reporting_days"] if e else 0
        if (m == origin and n >= 1) or (m != origin and n >= min_days):
            cands.append(m)
    return cands


def _wins_before(x, ser, origin, m, t, days, q, trip) -> int:
    """Days in the `days` days before t on which q qtl sent to m beat selling at origin by more than the trip."""
    wins, dd = 0, t - dt.timedelta(days=days)
    while dd <= t - dt.timedelta(days=1):
        a_, h_ = ser.get(m, {}).get(dd), ser.get(origin, {}).get(dd)
        if a_ and h_ and q * (x.net(a_[0]) - x.net(h_[0])) - trip > EPS:
            wins += 1
        dd += dt.timedelta(days=1)
    return wins


def track_record(x, s, origin, reach, km, est, ser, as_of, track_days, days, min_days, per_km, cap_q, home_km,
                 estimator, close_call, excluded_far=None, k_rule=None) -> dict:
    """One full truck replayed on each day the origin reported, using only reports from the days before."""
    out = {"decision_days": 0, "skipped": 0, "stayed_home": 0, "won": 0, "not_ahead": 0, "no_report": 0,
           "mean_gain": None, "median_gain_went": None, "median_regret": None, "days": []}
    gains, went, regrets = [], [], []
    t = as_of - dt.timedelta(days=track_days - 1)
    while t <= as_of:
        home_today = ser.get(origin, {}).get(t)
        if home_today is None:
            t += dt.timedelta(days=1)
            continue
        out["decision_days"] += 1
        cands = _day_candidates(est, reach, origin, t, min_days)
        if origin not in cands:
            out["skipped"] += 1
            out["days"].append({"date": t.isoformat(), "outcome": "skipped"})
            t += dt.timedelta(days=1)
            continue

        def netq(m, price):
            return x.net(price) - per_km * km[m] / cap_q

        if k_rule:                                # the manager's winning-days rule applies on history too
            cands = [m for m in cands if m == origin or
                     _wins_before(x, ser, origin, m, t, days, cap_q, per_km * (km[m] - home_km)) >= k_rule]

        pe = {m: (est[(m, t)]["latest"] if estimator == "latest" else est[(m, t)]["median"]) for m in cands}
        pick = max(cands, key=lambda m: (netq(m, pe[m]), -km[m]))
        home_real = netq(origin, home_today[0])
        reported = [m for m in reach if ser.get(m, {}).get(t)]
        hindsight = max(netq(m, ser[m][t][0]) for m in reported)
        rec = {"date": t.isoformat(), "pick": pick}
        if pick == origin:
            out["stayed_home"] += 1
            gains.append(0.0)
            regrets.append(hindsight - home_real)
            rec["outcome"] = "stayed home"
        elif ser.get(pick, {}).get(t) is None:
            out["no_report"] += 1
            rec["outcome"] = "no report"
        else:
            g = netq(pick, ser[pick][t][0]) - home_real
            gains.append(g)
            went.append(g)
            regrets.append(hindsight - netq(pick, ser[pick][t][0]))
            key = "won" if g > close_call else "not_ahead"
            out[key] += 1
            rec["outcome"] = "won" if key == "won" else "not ahead"
            rec["gain_rs_per_qtl"] = num(g)
        out["days"].append(rec)
        t += dt.timedelta(days=1)
    if gains:
        out["mean_gain"] = num(st.mean(gains))
    if went:
        out["median_gain_went"] = num(st.median(went))
    if regrets:
        out["median_regret"] = num(st.median(regrets))
    return out


def plan_replay(x, s, origin, cands_fn, reach, km, est, ser, as_of, track_days, days, min_days, per_km, cap, cap_q,
                home_km, q_total, estimator, close_call, k_rule) -> dict:
    """The whole recommended plan (every load, the cap, the user's rule) replayed on each decision day."""
    out = {"days": 0, "won": 0, "not_ahead": 0, "stayed_home": 0, "no_report": 0, "skipped": 0,
           "total_gain_rs": 0.0, "per_day": []}
    loads = solver.split_loads(q_total, cap_q)
    t = as_of - dt.timedelta(days=track_days - 1)
    while t <= as_of:
        home_today = ser.get(origin, {}).get(t)
        if home_today is None:
            t += dt.timedelta(days=1)
            continue
        cands = _day_candidates(est, reach, origin, t, min_days)
        if origin not in cands:
            out["skipped"] += 1
            t += dt.timedelta(days=1)
            continue
        out["days"] += 1
        pe = {m: x.net(est[(m, t)]["latest"] if estimator == "latest" else est[(m, t)]["median"]) for m in cands}

        def value(m, q, prices=pe):
            if m not in prices:
                return None
            if k_rule and m != origin and _wins_before(x, ser, origin, m, t, days, q, per_km * (km[m] - home_km)) < k_rule:
                return None
            return q * prices[m] - per_km * km[m]

        sol = solver.solve_all(loads, value, cands, origin, cap, km)
        plan = sol.best.assign
        home_total = sum(q * x.net(home_today[0]) - per_km * home_km for q in loads)
        if all(m == origin for m in plan):
            out["stayed_home"] += 1
            out["per_day"].append({"date": t.isoformat(), "outcome": "stayed home"})
        elif any(ser.get(m, {}).get(t) is None for m in plan):
            out["no_report"] += 1
            out["per_day"].append({"date": t.isoformat(), "outcome": "no report"})
        else:
            real = sum(q * x.net(ser[m][t][0]) - per_km * km[m] for m, q in zip(plan, loads))
            g = real - home_total
            out["total_gain_rs"] += g
            key = "won" if g / q_total > close_call else "not_ahead"
            out[key] += 1
            out["per_day"].append({"date": t.isoformat(), "outcome": key, "gain_rs": num(g),
                                   "plan": [{"mandi": m, "qtl": num(q)} for m, q in zip(plan, loads)]})
        t += dt.timedelta(days=1)
    out["total_gain_rs"] = num(out["total_gain_rs"])
    return out


# ---------------------------------------------------------------- check_trip_quote
def check_trip_quote(s: Store, a: dict) -> dict:
    inputs = dict(a)
    x = Ctx(s, a, "check_trip_quote").commodity()
    for key in ("origin", "destination"):
        if not x.error:
            x.mandi(key, need_coords=False)
    if x.error:
        return null(x.error, inputs)
    if x.origin == x.destination:
        return null("origin and destination are the same mandi", inputs)
    q = num(float(a["quantity_qtl"]))
    c_trip, c_rate = a.get("trip_cost_rs"), a.get("trip_cost_rs_per_qtl")
    if c_trip not in (None, "") and c_rate not in (None, ""):
        return null("give the trip cost either for the whole trip or per quintal, not both", inputs)
    quote = None
    if c_trip not in (None, ""):
        quote = float(c_trip)
    elif c_rate not in (None, ""):
        quote = float(c_rate) * q
    last = s.last_date
    d_to = dt.date.fromisoformat(str(a["date_to"])) if a.get("date_to") else last
    if d_to > last:
        x.assumptions.append({"about": "date", "chose": f"{dfmt(last)}, the last date in the data", "other": ""})
        d_to = last
    d_from = dt.date.fromisoformat(str(a["date_from"])) if a.get("date_from") else d_to - dt.timedelta(days=6)
    if d_from > d_to:
        return null("date_from is after date_to", inputs)
    x.variety([x.origin, x.destination], d_from, d_to)
    if x.error:
        return null(x.error, inputs)
    x.costs()
    ser = s.series(x.c, x.v, x.mode, [x.origin, x.destination], d_from, d_to)
    k = a.get("min_winning_days")
    k = None if k in (None, 0, "") else int(k)
    if k is not None and k < 0:
        return null("min_winning_days must be 1 or more", inputs)
    need_total = bool(a.get("require_break_even_total", False))

    rows, unmatched = [], []
    dd = d_from
    while dd <= d_to:
        h, de = ser[x.origin].get(dd), ser[x.destination].get(dd)
        if h and de:
            room = q * (x.net(de[0]) - x.net(h[0]))
            rows.append({"date": dd.isoformat(), "home_price": num(h[0]), "dest_price": num(de[0]),
                         "room_rs": num(room), "home_lines": h[1], "dest_lines": de[1]})
        elif h or de:
            unmatched.append({"date": dd.isoformat(), "reported": x.origin if h else x.destination})
        dd += dt.timedelta(days=1)
    n = len(rows)
    f = Facts()
    f.add("Quantity", q, "qtl")
    if quote is not None:
        f.add("Trip cost (whole trip)", quote, "rs",
              formula=(f"{num(c_rate)} × {q} qtl" if c_rate not in (None, "") else None))
    f.add("Window start", d_from.isoformat(), "date")
    f.add("Window end", d_to.isoformat(), "date")
    f.add(f"Days both {x.origin} and {x.destination} reported", n, "days")
    f.add("Days only one of them reported", len(unmatched), "days")
    for r in rows:
        r["fact"] = f.add(f"Room for freight on {dfmt(dt.date.fromisoformat(r['date']))} "
                          f"({q} qtl × ({x.destination} − {x.origin}))", r["room_rs"], "rs",
                          lines=r["home_lines"] + r["dest_lines"], entity=[x.origin, x.destination])
    ans = {"matched_dates": [r["date"] for r in rows], "rooms_rs": [r["room_rs"] for r in rows], "days": rows,
           "unmatched": unmatched, "quote_rs": num(quote) if quote is not None else None}
    if n == 0:
        seen = {m: s.q("SELECT variety, count(DISTINCT d) FROM rows WHERE mandi = ? AND commodity = ? AND d BETWEEN ? AND ? "
                       "GROUP BY 1 ORDER BY 2 DESC, 1", [m, x.c, d_from, d_to]) for m in (x.origin, x.destination)}
        parts, checks, ev = [], [], []
        for m, got in seen.items():
            if got:      # every row it did publish in the window, so the dates can be read off
                parts.append(f"{m} reported " + ", ".join(f"{v} on {k} day{'s' if k != 1 else ''}" for v, k in got))
                ev += [r[0] for r in s.q("SELECT line FROM rows WHERE mandi = ? AND commodity = ? AND d BETWEEN ? AND ? "
                                         "ORDER BY line", [m, x.c, d_from, d_to])]
            else:                                  # say when the silent yard last and next reported
                h = around(s, m, x.c, d_from, d_to)
                parts.append(f"{m} reported no {x.c}" + (f" ({h})" if h else ""))
                checks.append(count_check(s, m, x.c, None, d_from, d_to,
                                          f"{m}'s {x.c} rows from {dfmt(d_from)} to {dfmt(d_to)}"))
                ev += lines_on(s, m, x.c, around_dates(s, m, x.c, d_from, d_to))
        said = "; ".join(parts)
        return null(f"there is no day between {dfmt(d_from)} and {dfmt(d_to)} on which both {x.origin} and "
                    f"{x.destination} reported {x.v} {x.c}, so the quote cannot be tested ({said})", inputs,
                    checks=checks, lines_used=ev)
    rooms = [r["room_rs"] for r in rows]
    fid = {}
    ans["fact_ids"] = fid
    if quote is not None:
        adv = [r - quote for r in rooms]
        wins = sum(v > EPS for v in adv)
        ties = sum(abs(v) <= EPS for v in adv)
        losses = n - wins - ties
        ans.update({"wins": wins, "ties": ties, "losses": losses, "sum_rs": num(sum(adv)),
                    "worst_rs": num(min(adv)), "best_rs": num(max(adv))})
        pair = [x.origin, x.destination]
        fid["wins"] = f.add(f"Days the trip beat selling at {x.origin} (at this quote)", wins, "days", entity=pair)
        fid["ties"] = f.add("Days it tied", ties, "days", entity=pair)
        fid["losses"] = f.add("Days it lost", losses, "days", entity=pair)
        fid["sum"] = f.add("If the trip had run on every matched day: total over selling at home", sum(adv), "rs",
                           entity=pair)
        fid["worst"] = f.add("Worst day", min(adv), "rs", entity=pair)
        fid["best"] = f.add("Best day", max(adv), "rs", entity=pair)
    # Each rule the manager asked for is in exactly one state: feasible (a whole-rupee ceiling of zero or more),
    # impossible (even a free trip fails it), or short_history (fewer matched days than the rule needs). A quote
    # "that meets all your rules" exists only when every asked rule is feasible. Otherwise no combined figure is
    # returned anywhere, and the tool says which rule fails and why, as a fact in its own words.
    pair = [x.origin, x.destination]
    span = f"{dfmt(d_from)} to {dfmt(d_to)}"
    n_days = f"{n} matched day{'s' if n != 1 else ''}"
    total_room = sum(rooms)
    free_wins = sum(r > EPS for r in rooms)          # a free trip wins only on these: the most any quote can win
    rules, late = [], []                             # late: new facts go after the old ones, so old ids stay put
    if k is not None:
        asked = f"beat selling at {x.origin} on at least {k} day{'s' if k != 1 else ''}"
        ans["max_quote_for_k_rs"] = None
        if k > n:
            ans["k_note"] = f"the history has only {n} matched days"
            f.add("Matched days available for your rule", n, "days")
            rules.append({"key": "min_winning_days", "rule": asked, "state": "short_history", "why": (
                f"The rule to {asked} cannot be judged: {x.origin} and {x.destination} both reported on only "
                f"{n} day{'s' if n != 1 else ''} from {span}, fewer than the {k} the rule needs.")})
        elif free_wins < k:
            ans["k_note"] = f"even a free trip wins on fewer than {k} days"
            late.append(("free_wins", f"Days {x.destination} paid more than {x.origin} "
                                      "(a free trip wins only on these, so no quote can win on more)", free_wins, "days"))
            got = (f"on only {free_wins} of the {n_days}" if free_wins else f"on none of the {n_days}")
            most = f"only {free_wins} day{'s' if free_wins != 1 else ''}" if free_wins else "none"
            rules.append({"key": "min_winning_days", "rule": asked, "state": "impossible", "why": (
                f"No quote can {asked}: {x.destination} paid more than {x.origin} {got} ({span}), "
                f"so even a free trip wins on {most}.")})
        else:
            boundary = sorted(rooms, reverse=True)[k - 1]
            mq = math.ceil(boundary - 1e-9) - 1
            ans["max_quote_for_k_rs"] = mq
            fid["max_quote_for_k"] = f.add(f"Highest whole-rupee quote that still beats home on at least {k} days",
                                           mq, "rs", entity=pair,
                                           formula=f"must be under the {k}th largest room, {rs(boundary)}")
            rules.append({"key": "min_winning_days", "rule": asked, "state": "feasible", "highest_quote_rs": mq})
    be = math.floor(total_room / n + 1e-9)
    if be >= 0:
        ans["break_even_state"] = "feasible"
        ans["break_even_quote_rs"] = be
        fid["break_even"] = f.add("Highest whole-rupee quote at which the trips together do not lose money", be, "rs",
                                  entity=pair, formula=f"floor({rs(total_room)} ÷ {n})")
    else:                                            # a ceiling below zero is not a quote anyone can be charged
        ans["break_even_state"] = "impossible"
        ans["break_even_quote_rs"] = None
        late.append(("rooms_total", f"Room for freight added up over the {n_days} (below zero: {x.destination} "
                                    f"paid less than {x.origin} over these days)", total_room, "rs"))
    be_why = (f"No quote of ₹0 or more breaks even: over the {n_days} ({span}) the room for freight adds up to "
              f"{rs(total_room)}, so the trips together lose money even if the truck is free.")
    if need_total:
        rules.append({"key": "break_even_total", "rule": "not lose money over all the matched days together",
                      **({"state": "feasible", "highest_quote_rs": be} if be >= 0 else
                         {"state": "impossible", "why": be_why})})
    if rules:
        ans["rules"] = rules
        failing = [r for r in rules if r["state"] != "feasible"]
        if not failing:
            ans["rules_state"] = "feasible"
            top = min(r["highest_quote_rs"] for r in rules)
            ans["highest_quote_rs"] = top
            fid["highest"] = f.add("Highest quote that meets all your rules", top, "rs", entity=pair)
        else:
            ans["rules_state"] = ("impossible" if any(r["state"] == "impossible" for r in failing)
                                  else "short_history")
            what = "your rule" if len(rules) == 1 else "both of your rules"
            alone = [f"On its own, the rule to {r['rule']} allows a quote of up to {rs(r['highest_quote_rs'])}."
                     for r in rules if r["state"] == "feasible"]
            ans["no_quote_reason"] = " ".join([f"There is no highest quote that meets {what}."]
                                              + [r["why"] for r in failing] + alone)
    prem = st.median([r / q for r in rooms])
    f.add(f"Median premium of {x.destination} over {x.origin} on matched days", prem, "rs_per_qtl", entity=pair)
    for key, label, value, unit in late:
        fid[key] = f.add(label, value, unit, entity=pair)
    if ans["break_even_state"] == "impossible" and not need_total:
        fid["break_even_none"] = f.add("Why there is no break-even quote (the tool's own words)", be_why, "text")
    if ans.get("no_quote_reason"):
        fid["no_quote"] = f.add("Why no quote meets all your rules (the tool's own words)", ans["no_quote_reason"],
                                "text")
    return {
        "answer": ans, "facts": f.items,
        "rule": (f"Room for freight on a day = {q} qtl × (net price at {x.destination} − net price at {x.origin}), "
                 "on days both reported. A quote wins a day when it is below that day's room."
                 + (" Each rule you set is feasible (it has a highest quote of ₹0 or more), impossible (even a free "
                    "trip fails it) or short of matched days; a highest quote that meets all your rules exists only "
                    "when every rule is feasible." if rules else "")),
        "assumptions": x.assumptions + [{"about": "distance", "chose": "your quote replaces the road estimate, so "
                                          "same-town yards are allowed here", "other": ""}],
        "inputs": {**inputs, "commodity": x.c, "variety": x.v, "origin": x.origin, "destination": x.destination,
                   "date_from": d_from.isoformat(), "date_to": d_to.isoformat()},
        "resolved": x.resolved, "excluded": [],
        "coverage": f"{dfmt(d_from)} to {dfmt(d_to)}: {n} matched days, {len(unmatched)} with one side missing",
        "lines_used": sorted({ln for r in rows for ln in r["home_lines"] + r["dest_lines"]}),
    }
