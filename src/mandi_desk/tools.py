"""dataset_info, get_prices and compare_prices: lookups and comparisons, every value with its lines."""
from __future__ import annotations

import difflib

import datetime as dt
import statistics as st

from .db import Store
from .rule import Ctx, Facts, around, around_dates, count_check, dfmt, last_day, lines_on, nearest_reporting, null, num

LICENCE = ("Prices: Agmarknet via data.gov.in, Government Open Data License - India (GODL-India). "
           "Coordinates and road distances: © OpenStreetMap contributors (ODbL 1.0), routed with OSRM.")
NOTES = [
    "Pole and Red: some yards label the red crop Pole; Pole counts as Red unless strict_variety is set "
    "(Pimpalgaon Baswant main yard from 2 Nov and Nashik from 1 Dec publish no Red rows).",
    "In August many markets were published under two names; identical rows are counted once.",
    "Diwali: only 0 to 3 Nashik mandis reported each day from 6 to 12 Nov. A gap is missing data, not a closure.",
]
NOT_IN_DATA = [
    {"field": "arrival quantities (how much came to a yard)",
     "note": "arrival_date is the date of the report, not a volume; Agmarknet publishes arrivals in a separate report"},
    {"field": "quality beyond Agmarknet's variety and grade labels", "note": "graded at the yard, not published"},
    {"field": "payment terms or delays", "note": "not published"},
    {"field": "retail prices", "note": "a different series (Department of Consumer Affairs)"},
    {"field": "weather, forecasts, policy", "note": "outside this dataset"},
]


def dataset_info(s: Store, a: dict | None = None) -> dict:
    f = Facts()
    rows_raw = s.q("SELECT count(*) FROM prices")[0][0]
    rows = s.q("SELECT count(*) FROM rows")[0][0]
    f.add("Rows as published", rows_raw, "count")
    f.add("Rows after counting identical rows once", rows, "count")
    f.add("First date", s.first_date.isoformat(), "date")
    f.add("Last date (\"today\" means this day)", s.last_date.isoformat(), "date")
    n_with = sum(1 for v in s.mandis.values() if v["lat"] is not None)
    f.add("Mandis", len(s.mandis), "count")
    f.add("Mandis with road distances (can be an origin or a destination)", n_with, "count")
    comm = []
    for c, v, d0, d1, n, nm in s.q("SELECT commodity, variety, min(d), max(d), count(*), count(DISTINCT mandi) "
                                   "FROM rows GROUP BY 1, 2 ORDER BY 1, 5 DESC, 2"):
        comm.append({"commodity": c, "variety": v, "first": d0.isoformat(), "last": d1.isoformat(), "rows": n,
                     "mandis": nm})
    districts = sorted({v["district"] for v in s.mandis.values() if v["district"]})
    for n in NOTES:
        f.add("A note on the data (the tool's own words)", n, "text")
    answer = {
        "commodities": comm, "districts": districts, "today": s.last_date.isoformat(),
        "units": "prices are rupees per quintal (100 kg)",
        "glossary": {"modal price": "the price at which most of the day's lots sold",
                     "quintal": "100 kg", "reporting day": "a date on which the mandi uploaded at least one price",
                     "tomorrow": "the next trading day after the last date in the data"},
        "not_in_data": NOT_IN_DATA,
        "notes": NOTES,
        "licence": LICENCE,
    }
    return {"answer": answer, "facts": f.items, "rule": "", "assumptions": [], "inputs": {},
            "coverage": f"data runs {dfmt(s.first_date)} to {dfmt(s.last_date)}", "excluded": []}


def _dates(x: Ctx, a: dict):
    last = x.s.last_date
    if a.get("date"):
        d = dt.date.fromisoformat(str(a["date"]))
        return d, d
    d_to = dt.date.fromisoformat(str(a["date_to"])) if a.get("date_to") else last
    d_from = dt.date.fromisoformat(str(a["date_from"])) if a.get("date_from") else d_to - dt.timedelta(days=6)
    return d_from, d_to


def get_prices(s: Store, a: dict) -> dict:
    inputs = dict(a)
    x = Ctx(s, a, "get_prices").commodity()
    if not x.error:
        x.mandi("market", need_coords=False)
    if x.error:
        return null(x.error, inputs)
    d_from, d_to = _dates(x, a)
    if d_to > s.last_date:
        x.assumptions.append({"about": "date", "chose": f"data ends {dfmt(s.last_date)}", "other": ""})
        d_to = s.last_date
    if d_from > d_to:
        return null("date_from is after date_to", inputs)
    if (d_to - d_from).days > 62:
        return null("that range is longer than two months; use compare_prices for a summary", inputs)
    m = x.market
    labels = None
    if a.get("variety"):
        r = s.resolve_variety(x.c, a["variety"])
        if r.value is None:
            return null(f"no {x.c} variety called '{a['variety']}'; the data has "
                        + ", ".join(s.varieties.get(x.c, [])), inputs)
        grp = s.groups.get(r.value, r.value)
        if a.get("strict_variety") or (r.value in s.groups and grp != r.value):
            labels = [r.value]
        else:
            labels = [v for v in s.varieties.get(x.c, []) if s.groups.get(v, v) == grp]
    sql = ("SELECT line, d, variety, grade, min_price, max_price, modal_price, flag, also_published_as FROM flagged "
           "WHERE mandi = ? AND commodity = ? AND d BETWEEN ? AND ? ORDER BY d, line")
    params = [m, x.c, d_from, d_to]
    got = s.q(sql, params)
    missing_variety = None
    if labels is not None:
        published = sorted({r[2] for r in got})
        kept = [r for r in got if r[2] in labels]
        if not kept and got:
            x.assumptions.append({"about": "variety", "chose": f"no rows labelled {a['variety']}; showing what "
                                  f"{m} published: " + ", ".join(published), "other": ""})
            missing_variety = r.value or a["variety"]
            kept = got
        elif any(r[2] != r_req for r in kept for r_req in [s.resolve_variety(x.c, a["variety"]).value]):
            used = sorted({r[2] for r in kept})
            x.assumptions.append({"about": "variety", "chose": f"{', '.join(used)} rows (Pole counts as Red)",
                                  "other": "set strict_variety for one label only"})
        got = kept
    if not got:
        span = f"on {dfmt(d_from)}" if d_from == d_to else f"from {dfmt(d_from)} to {dfmt(d_to)}"
        near = nearest_reporting(s, m, x.c, d_from, d_to)
        others = f"; the nearest mandis that reported {x.c} {span}: {', '.join(near)}" if near else ""
        cover = f"data runs {dfmt(s.first_date)} to {dfmt(s.last_date)}"
        named = [ln for n in near for ln in lines_on(s, n, x.c, [last_day(s, n, x.c, None, d_from, d_to)])[:1]]
        if not s.q("SELECT count(*) FROM rows WHERE mandi = ? AND commodity = ?", [m, x.c])[0][0]:
            trades = [r[0] for r in s.q("SELECT DISTINCT commodity FROM rows WHERE mandi = ? ORDER BY 1", [m])]
            return null(f"{m} reports no {x.c} at all in this data" + (f" (it reports {', '.join(trades)})" if trades else "")
                        + others, inputs, coverage=cover, lines_used=named,
                        checks=[count_check(s, m, x.c, counts=f"{m}'s {x.c} rows in the whole file")])
        hint = around(s, m, x.c, d_from, d_to)
        return null(f"{m} has no {x.c} rows {span}" + (f" ({hint})" if hint else "") + others, inputs, coverage=cover,
                    lines_used=lines_on(s, m, x.c, around_dates(s, m, x.c, d_from, d_to)) + named,
                    checks=[count_check(s, m, x.c, None, d_from, d_to, f"{m}'s {x.c} rows {span}")])
    f = Facts()
    out = []
    detailed = len(got) <= 12
    if missing_variety:          # the asked label is absent: say so as a fact, so the reply cannot pass Red off as Unhali
        span = dfmt(d_from) if d_from == d_to else f"{dfmt(d_from)} to {dfmt(d_to)}"
        f.add(f"Rows labelled {missing_variety} that {m} reported for {span} (the rows below carry other labels)", 0,
              "count", entity=m)
    for line, d, var, grade, mn, mx, modal, flag, also in got:
        row = {"line": line, "date": d.isoformat(), "variety": var, "grade": grade, "min": num(mn), "max": num(mx),
               "modal": num(modal), "flag": flag, "also_published_as": list(also or [])}
        tag = f"{m} {var} {x.c}, {dfmt(d)}" + (f" ({grade})" if grade and grade != "FAQ" else "")
        row["fact_modal"] = f.add(f"{tag}: modal price", modal, "rs_per_qtl", lines=[line], entity=m)
        if detailed:
            row["fact_min"] = f.add(f"{tag}: minimum price", mn, "rs_per_qtl", lines=[line], entity=m)
            row["fact_max"] = f.add(f"{tag}: maximum price", mx, "rs_per_qtl", lines=[line], entity=m)
        out.append(row)
    days = {}
    for r in out:
        if not r["flag"]:
            days.setdefault(r["date"], []).append(r)
    for d, rs_ in days.items():
        if len(rs_) > 1:
            f.add(f"{m} {x.c}, {dfmt(dt.date.fromisoformat(d))}: median of the day's {len(rs_)} rows",
                  st.median(r["modal"] for r in rs_), "rs_per_qtl", lines=[r["line"] for r in rs_], entity=m)
    f.add("Rows returned", len(out), "count")
    return {"answer": {"mandi": m, "commodity": x.c, "rows": out,
                       **({"asked_variety_not_reported": missing_variety} if missing_variety else {})}, "facts": f.items,
            "rule": "rows as published; identical rows are shown once with the other line numbers",
            "assumptions": x.assumptions, "inputs": inputs, "resolved": x.resolved,
            "coverage": f"{dfmt(d_from)} to {dfmt(d_to)}", "excluded": [], "sql": sql,
            "params": [str(p) for p in params], "rows_used": len(out), "lines_used": [r["line"] for r in out]}


def compare_prices(s: Store, a: dict) -> dict:
    inputs = dict(a)
    x = Ctx(s, a, "compare_prices").commodity()
    if x.error:
        return null(x.error, inputs)
    d_from = dt.date.fromisoformat(str(a["date_from"]))
    d_to = dt.date.fromisoformat(str(a["date_to"]))
    notes = []
    if d_to > s.last_date:
        notes.append(f"data ends {dfmt(s.last_date)}, so the range is partial")
        d_to = s.last_date
    if d_from < s.first_date:
        notes.append(f"data starts {dfmt(s.first_date)}, so the range is partial")
        d_from = s.first_date
    if d_from > d_to:
        return null("date_from is after date_to", inputs)
    group_by = a.get("group_by", "market")
    stat = a.get("stat", "median")
    limit = int(a.get("limit", 10))
    district = a.get("district")
    mandis = list(s.mandis)
    if district:
        mandis = [m for m in mandis if (s.mandis[m]["district"] or "").casefold() == str(district).casefold()]
        if not mandis:
            return null(f"no district called '{district}'", inputs)
    x.variety(mandis, d_from, d_to)
    if x.error:
        return null(x.error, inputs)
    ser = s.series(x.c, x.v, x.mode, mandis, d_from, d_to)
    groups: dict = {}
    for m, by_d in ser.items():
        for d, (price, lines, _) in by_d.items():
            if group_by == "district":
                key = s.mandis[m]["district"]
            elif group_by == "week":
                key = (d - dt.timedelta(days=d.weekday())).isoformat()
            else:
                key = m
            g = groups.setdefault(key, {"prices": [], "lines": [], "days": set(), "mandis": set()})
            g["prices"].append(price)
            g["lines"] += lines
            g["days"].add(d)
            g["mandis"].add(m)
    fn = {"median": st.median, "mean": st.mean, "max": max}[stat]
    ranked = sorted(groups.items(), key=lambda kv: (-fn(kv[1]["prices"]), kv[0]))
    if group_by == "week":
        ranked = sorted(groups.items())
    f = Facts()
    out = []
    for key, g in ranked[:limit] if group_by != "week" else ranked:
        val = fn(g["prices"])
        lab = {"market": f"{key}", "district": f"{key} district", "week": f"week of {key}"}[group_by]
        item = {"group": key, "value": num(val), "reporting_days": len(g["days"]), "mandis": len(g["mandis"]),
                "lines": sorted(g["lines"])}
        item["fact"] = f.add(f"{lab}: {stat} of daily {x.v} {x.c} prices", val, "rs_per_qtl", lines=g["lines"],
                             entity=key if group_by == "market" else None)
        item["fact_days"] = f.add(f"{lab}: reporting days", len(g["days"]), "days",
                                  entity=key if group_by == "market" else None)
        out.append(item)
    f.add("Groups compared", len(groups), "count")
    for n_ in notes:
        x.assumptions.append({"about": "dates", "chose": n_, "other": ""})
    # No variety named: the ranking covers the most reported label only. Yards that sold the same commodity under
    # other labels are not ranked, but the manager should know they exist and what they paid.
    other_labels = []
    if not a.get("variety") and group_by == "market":
        taken = {m for m, by_d in ser.items() if by_d}      # series() lists every mandi asked, even empty
        rows = s.q("SELECT mandi, variety, d, median(modal_price), list(line) FROM rows WHERE commodity = ? AND "
                   "d BETWEEN ? AND ? AND list_contains(?, mandi) GROUP BY ALL", [x.c, d_from, d_to, mandis])
        per: dict = {}
        for m, v, d, price, lines in rows:
            if m in taken or s.groups.get(v, v) == x.v:
                continue
            g = per.setdefault((m, v), {"prices": [], "lines": [], "days": set()})
            g["prices"].append(price)
            g["lines"] += lines
            g["days"].add(d)
        best = sorted(per.items(), key=lambda kv: (-fn(kv[1]["prices"]), kv[0]))
        # The comparison with the top of the ranking is computed here, not left to the model: in an eval run the
        # model once wrote that a not-ranked yard at Rs 1,700 "was higher than" Panvel at Rs 2,250.
        top = out[0] if out else None

        def vs_top(val):
            if top is None:
                return None
            d = num(val) - top["value"]
            return "above" if d > 0 else "below" if d < 0 else "equal to"
        for (m, v), g in best[:5]:
            val = fn(g["prices"])
            item = {"mandi": m, "variety": v, "value": num(val), "reporting_days": len(g["days"]),
                    "lines": sorted(g["lines"]), "vs_top": vs_top(val)}
            item["fact"] = f.add(f"Not ranked: {m} reported {x.c} only as '{v}'; its {stat} daily price"
                                 + (f" ({item['vs_top']} the top ranked, {top['group']})" if top else ""), val,
                                 "rs_per_qtl", lines=g["lines"], entity=m)
            other_labels.append(item)
        if per:
            f.add(f"Mandis not ranked because they label {x.c} differently", len({m for m, _ in per}), "count")
            if top is not None:
                above = sorted(m for (m, _), g in per.items() if vs_top(fn(g["prices"])) == "above")
                f.add(f"Of those, mandis whose {stat} price was above the top ranked ({top['group']})"
                      + (f": {', '.join(above)}" if above else ""), len(above), "count")
            x.assumptions.append({"about": "labels", "chose": f"ranked only rows labelled {x.v}",
                                  "other": f"{len({m for m, _ in per})} more mandis sold {x.c} under other labels "
                                           f"(listed as not ranked); name a variety to rank them"})
    lines_used = sorted({ln for _, g in groups.items() for ln in g["lines"]})
    return {"answer": {"group_by": group_by, "stat": stat, "items": out, "other_labels": other_labels}, "facts": f.items,
            "rule": f"{stat} of each mandi's daily price (the median of that day's rows), grouped by {group_by}",
            "assumptions": x.assumptions, "inputs": {**inputs, "variety": x.v}, "resolved": x.resolved,
            "coverage": f"{dfmt(d_from)} to {dfmt(d_to)}", "excluded": [], "rows_used": len(lines_used),
            "lines_used": lines_used}


def name_map(s: Store) -> dict:
    """Every way the data names a mandi (yard names, raw Agmarknet market names, aliases incl. Devanagari),
    lower-cased, mapped to the mandi. The chat service reads this as a resource for its entity check."""
    names: dict = {}
    for m in s.mandis:
        names[m.casefold()] = m
    for m in s.mandis:
        base = m.split(" (")[0].strip().casefold()
        names.setdefault(base, m)
    for mk, m in s.markets.items():
        names.setdefault(mk.casefold(), m)
    for a, c in s.aliases.get("market", {}).items():
        names.setdefault(a, c if c in s.mandis else s.markets.get(c, c))
    return names


def keyterms(s: Store, limit: int = 50) -> list[str]:
    """Words a speech recogniser should expect from this manager: the spoken names of the busiest yards around
    Nashik (aliases first, as people say them: Sinnar, Vinchur, Niphad), then local words for the produce."""
    busy = [m for (m,) in s.q("SELECT mandi FROM rows GROUP BY mandi ORDER BY count(*) DESC, mandi")]
    near = [m for m in busy if s.mandis.get(m, {}).get("lat") is not None and "private" not in m]
    near.sort(key=lambda m: s.mandis[m]["district"] != "Nashik")   # stable: Nashik district first, busiest first
    spoken = {}
    for a, c in s.aliases.get("market", {}).items():
        target = c if c in s.mandis else s.markets.get(c, c)
        if a.isascii():
            spoken.setdefault(target, []).append(a.title() if a.islower() else a)
    out = ["quintal", "kanda", "pyaz", "tamatar", "batata", "Pole", "Unhali"]
    for m in near:
        base = m.split("(")[0].split(" (")[0].strip()
        inner = m[m.find("(") + 1:m.find(")")].strip() if "(" in m else ""
        out += [base] + ([inner] if inner and "," not in inner else []) + spoken.get(m, [])
    seen, terms = set(), []
    for t in out:
        k = t.casefold()
        if not t or len(t) > 64 or k in seen or any(difflib.SequenceMatcher(None, k, x).ratio() > 0.85 for x in seen):
            continue                              # a spelling variant adds nothing for the recogniser
        seen.add(k)
        terms.append(t)
    return terms[:limit]
