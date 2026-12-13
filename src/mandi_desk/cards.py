"""What the page draws beside the model's words, described by the server (like the Excel workbook in sheets.py),
so the page stays a generic client that names no tool.

A card shows the tool's own answer. Its numbers are fact references ({"fact": "12"}), which the page turns into
values from the same envelope, so a card can only show what the tool computed. The per-day strips use the tool's
replay records directly. The driver text is built here from the same values, in plain words a driver can act on.
"""
from __future__ import annotations

import datetime as dt

from .fmt import num, rs


def _d(iso: str | None) -> str:
    if not iso:
        return ""
    d = dt.date.fromisoformat(str(iso)[:10])
    return f"{d.day} {d.strftime('%b')}"


KIND = {"won": "won", "not ahead": "not_ahead", "not_ahead": "not_ahead", "stayed home": "home",
        "no report": "noreport", "skipped": "skipped"}


def card(tool: str, env: dict) -> dict | None:
    ans = env.get("answer")
    if not isinstance(ans, dict):
        return None
    fn = {"plan_trucks": _plan, "check_trip_quote": _quote, "compare_prices": _compare}.get(tool)
    return fn(env, ans) if fn else None


def _plan(env: dict, ans: dict) -> dict:
    i = env.get("inputs", {})
    ids = ans.get("fact_ids", {})
    origin = i.get("origin")
    rows, share = [], []
    for t in ans.get("trucks", []):
        home = t["mandi"] == origin
        worth = ([{"fact": t["fact_wins"], "bare": True}, {"text": " of "}, {"fact": t["fact_matched"]}]
                 if t.get("fact_wins") else [{"text": "home", "muted": True}])
        rows.append([[{"text": f"Truck {t['truck']}"}],
                     [{"text": t["mandi"] + (" (home)" if home else "")}],
                     [{"fact": t["fact_qtl"]}],
                     [{"fact": t["fact_km"]}] if t.get("fact_km") and not home else [{"text": "0 km", "muted": True}],
                     [{"fact": t["fact_expected"], "sub": _d(t.get("latest_date"))}],
                     [{"fact": t["fact_net"]}],
                     [{"fact": t["fact_value"]}],
                     worth])
        if home:
            share.append(f"Truck {t['truck']}: sell {num(t['qtl'])} qtl here at {origin}.")
        else:
            share.append(f"Truck {t['truck']}: {t['mandi']}, {num(t['qtl'])} qtl, {num(t['road_km'])} km. "
                         f"Last price there {rs(t['latest_price'])}/qtl on {_d(t.get('latest_date'))}.")
    totals = [{"label": "Plan total", "fact": ids.get("total")},
              {"label": f"All at {origin}", "fact": ids.get("home")},
              {"label": "Gain", "fact": ids.get("gain"), "tone": "good" if (ans.get("gain_rs") or 0) > 0 else None}]
    if ids.get("cap_cost"):
        totals.append({"label": "The one-per-mandi limit costs", "fact": ids["cap_cost"]})
    ru = ans.get("runner_up") or {}
    if ru.get("fact_gap"):
        totals.append({"label": "Next best plan is behind by", "fact": ru["fact_gap"]})
    strips = []
    tr = ans.get("track_record") or {}
    if tr.get("days"):
        strips.append({
            "label": f"The same rule for one full truck, on each of the last {len(tr['days'])} decision days "
                     f"(only prices known the day before)",
            "days": [{"date": d["date"], "kind": KIND.get(d["outcome"], "skipped"),
                      "note": f"{_d(d['date'])}: {d['outcome']}" + (f", {d['pick']}" if d.get("pick") else "")
                              + (f", {rs(d['gain_rs_per_qtl'])}/qtl vs home" if d.get("gain_rs_per_qtl") is not None
                                 else "")} for d in tr["days"]],
            "legend": [{"kind": k, "label": lab, "fact": ids.get(f"tr_{key}")} for k, lab, key in
                       (("won", "beat home", "won"), ("not_ahead", "not ahead", "not_ahead"),
                        ("home", "stayed home", "stayed_home"), ("noreport", "no report", "no_report"),
                        ("skipped", "skipped", "skipped"))],
            "foot": [{"label": "Mean gain over selling at home", "fact": ids.get("tr_mean"),
                      "tone": "bad" if (tr.get("mean_gain") or 0) < 0 else "good"}] if ids.get("tr_mean") else []})
    fp = ans.get("plan_replay") or {}
    if fp.get("per_day"):
        strips.append({
            "label": f"This whole plan rule ({len(ans.get('trucks', []))} loads), on each of the last "
                     f"{len(fp['per_day'])} days",
            "days": [{"date": d["date"], "kind": KIND.get(d["outcome"], "skipped"),
                      "note": f"{_d(d['date'])}: {d['outcome'].replace('_', ' ')}"
                              + (f", {rs(d['gain_rs'])} vs all at home" if d.get("gain_rs") is not None else "")
                              + (": " + ", ".join(f"{p['mandi']} {num(p['qtl'])}" for p in d["plan"]) if d.get("plan") else "")}
                     for d in fp["per_day"]],
            "legend": [{"kind": k, "label": lab, "fact": ids.get(f"fp_{key}")} for k, lab, key in
                       (("won", "beat home", "won"), ("not_ahead", "not ahead", "not_ahead"),
                        ("home", "kept all home", "stayed_home"), ("noreport", "no report", "no_report"))],
            "foot": [{"label": "Total over selling everything at home", "fact": ids.get("fp_total"),
                      "tone": "bad" if (fp.get("total_gain_rs") or 0) < 0 else "good"}]})
    as_of = i.get("as_of")
    text = "\n".join([f"{num(i.get('quantity_qtl'))} qtl {i.get('variety') or ''} {i.get('commodity', '')} from {origin}, "
                      f"plan made on prices up to {_d(as_of)}".replace("  ", " "), *share,
                      "These are published market prices from earlier days, not offers. Phone the mandi "
                      "before loading."])
    return {"title": f"Where the trucks go: {num(i.get('quantity_qtl'))} qtl {i.get('variety') or ''} "
                     f"{i.get('commodity', '')} from {origin}".replace("  ", " "),
            "head": ["", "to", "load", "road", "price used", "net per qtl", "load value",
                     "days it beat home by more than the trip"],
            "rows": rows, "totals": totals, "strips": strips,
            "share": {"label": "Copy for the drivers", "text": text}}


def _quote(env: dict, ans: dict) -> dict:
    i = env.get("inputs", {})
    ids = ans.get("fact_ids", {})
    o, dest = i.get("origin"), i.get("destination")
    quote = ans.get("quote_rs")
    rows, days = [], []
    for r in ans.get("days", []):
        room = r["room_rs"]
        kind = None
        if quote is not None:
            kind = "won" if room - quote > 1e-6 else "tie" if abs(room - quote) <= 1e-6 else "loss"
            days.append({"date": r["date"], "kind": kind,
                         "note": f"{_d(r['date'])}: room {rs(room)} vs quote {rs(quote)}"})
        rows.append([[{"text": _d(r["date"])}],
                     [{"text": rs(r["home_price"]), "muted": True, "lines": r["home_lines"]}],
                     [{"text": rs(r["dest_price"]), "muted": True, "lines": r["dest_lines"]}],
                     [{"fact": r["fact"]}],
                     [{"text": {"won": "trip wins", "tie": "tie", "loss": "trip loses", None: ""}[kind]}]])
    totals = [{"label": lab, "fact": ids[key]} for key, lab in
              (("wins", "Days the trip wins"), ("ties", "Ties"), ("losses", "Days it loses"),
               ("sum", "Total if it ran every day"), ("break_even", "Break-even quote"),
               ("max_quote_for_k", "Highest quote for your rule"), ("highest", "Highest quote meeting all rules"))
              if ids.get(key)]
    strips = [{"label": f"Each matched day at a quote of {rs(quote)}",
               "days": days,
               "legend": [{"kind": "won", "label": "trip wins", "fact": ids.get("wins")},
                          {"kind": "tie", "label": "tie", "fact": ids.get("ties")},
                          {"kind": "loss", "label": "trip loses", "fact": ids.get("losses")}]}] if days else []
    return {"title": f"Trip from {o} to {dest}, {num(i.get('quantity_qtl'))} qtl"
                     + (f", quote {rs(quote)}" if quote is not None else ""),
            "head": ["day", f"{o} price", f"{dest} price", "room for freight", "at your quote"],
            "rows": rows, "totals": totals, "strips": strips, "share": None}


def _compare(env: dict, ans: dict) -> dict:
    i = env.get("inputs", {})
    rows = [[[{"text": str(it["group"])}], [{"fact": it["fact"]}], [{"text": f"{it['reporting_days']} days", "muted": True}]]
            for it in ans.get("items", []) if it.get("fact")]
    for it in ans.get("other_labels", []):
        rows.append([[{"text": f"{it['mandi']} (labelled '{it['variety']}', not ranked)", "muted": True}],
                     [{"fact": it["fact"]}], [{"text": f"{it['reporting_days']} days", "muted": True}]])
    return {"title": f"{ans.get('stat', '')} {i.get('variety') or ''} {i.get('commodity', '')} price by "
                     f"{ans.get('group_by', '')}".replace("  ", " "),
            "head": [ans.get("group_by", ""), ans.get("stat", ""), "reported"], "rows": rows, "totals": [],
            "strips": [], "share": None}
