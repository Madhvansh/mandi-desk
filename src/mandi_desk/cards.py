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


# The drivers' message in the manager's language (drivers around Lasalgaon read Marathi or Hindi). Mandi names stay
# as the data spells them, so the driver and the receipt name the same yard.
WORDS = {"mr-IN": {"Onion": "कांदा", "Tomato": "टोमॅटो", "Potato": "बटाटा", "Red": "लाल", "Pole": "पोळ", "Unhali": "उन्हाळी"},
         "hi-IN": {"Onion": "प्याज़", "Tomato": "टमाटर", "Potato": "आलू", "Red": "लाल", "Pole": "पोळ", "Unhali": "उन्हाळी"}}
MONTHS = {"mr-IN": ["जानेवारी", "फेब्रुवारी", "मार्च", "एप्रिल", "मे", "जून", "जुलै", "ऑगस्ट", "सप्टेंबर", "ऑक्टोबर",
                    "नोव्हेंबर", "डिसेंबर"],
          "hi-IN": ["जनवरी", "फ़रवरी", "मार्च", "अप्रैल", "मई", "जून", "जुलाई", "अगस्त", "सितंबर", "अक्टूबर", "नवंबर",
                    "दिसंबर"]}
DRIVER = {
    "en-IN": {"label": "Message for the drivers",
              "head": "{q} qtl {v} {c} from {o}, plan made on prices up to {d}",
              "home": "Truck {n}: sell {qtl} qtl here at {o}.",
              "away": "Truck {n}: {m}, {qtl} qtl, {km} km. Last price there {p}/qtl on {d}.",
              "note": "These are published market prices from earlier days, not offers. Phone the mandi before loading."},
    "mr-IN": {"label": "चालकांसाठी संदेश",
              "head": "{o} येथून {q} क्विंटल {v} {c}: {d}पर्यंतच्या भावांवर केलेली योजना",
              "home": "गाडी {n}: {qtl} क्विंटल इथेच {o} येथे विका.",
              "away": "गाडी {n}: {m}, {qtl} क्विंटल, {km} किमी. तिथला शेवटचा भाव {p}/क्विंटल ({d}).",
              "note": "हे आधीच्या दिवसांचे प्रकाशित बाजारभाव आहेत, ऑफर नाहीत. गाडी भरण्याआधी बाजार समितीला फोन करा."},
    "hi-IN": {"label": "ड्राइवरों के लिए संदेश",
              "head": "{o} से {q} क्विंटल {v} {c}: {d} तक के भावों पर बनी योजना",
              "home": "ट्रक {n}: {qtl} क्विंटल यहीं {o} में बेचें।",
              "away": "ट्रक {n}: {m}, {qtl} क्विंटल, {km} किमी। वहाँ का आख़िरी भाव {p}/क्विंटल ({d})।",
              "note": "ये पिछले दिनों के प्रकाशित मंडी भाव हैं, ऑफ़र नहीं। लोड करने से पहले मंडी को फ़ोन करें।"},
}


def _dl(iso: str | None, lang: str) -> str:
    if not iso or lang not in MONTHS:
        return _d(iso)
    d = dt.date.fromisoformat(str(iso)[:10])
    return f"{d.day} {MONTHS[lang][d.month - 1]}"


def driver_texts(i: dict, trucks: list) -> dict:
    out = {}
    for lang, t in DRIVER.items():
        w = WORDS.get(lang, {})
        o = i.get("origin")
        lines = [t["head"].format(q=num(i.get("quantity_qtl")), v=w.get(i.get("variety") or "", i.get("variety") or ""),
                                  c=w.get(i.get("commodity", ""), i.get("commodity", "")), o=o,
                                  d=_dl(i.get("as_of"), lang)).replace("  ", " ")]
        for tr in trucks:
            if tr["mandi"] == o:
                lines.append(t["home"].format(n=tr["truck"], qtl=num(tr["qtl"]), o=o))
            else:
                lines.append(t["away"].format(n=tr["truck"], m=tr["mandi"], qtl=num(tr["qtl"]), km=num(tr["road_km"]),
                                              p=rs(tr["latest_price"]), d=_dl(tr.get("latest_date"), lang)))
        lines.append(t["note"])
        out[lang] = {"label": t["label"], "text": "\n".join(lines)}
    return out


KIND = {"won": "won", "not ahead": "not_ahead", "not_ahead": "not_ahead", "stayed home": "home",
        "no report": "noreport", "skipped": "skipped"}


def _label(env: dict, fid) -> str:
    return next((f["label"] for f in env.get("facts", []) if f["id"] == fid), "") if fid else ""


def _value(env: dict, fid):
    return next((f["value"] for f in env.get("facts", []) if f["id"] == fid), None) if fid else None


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
    no_home = bool(ans.get("no_home_price"))      # decision D8: the home mandi has no price to compare with
    rows = []
    for t in ans.get("trucks", []):
        home = t["mandi"] == origin
        worth = ([{"fact": t["fact_wins"], "bare": True}, {"text": " of "}, {"fact": t["fact_matched"]}]
                 if t.get("fact_wins") else [{"text": "home", "muted": True}])
        rows.append([[{"text": f"Truck {t['truck']}"}],
                     [{"text": t["mandi"] + (" (home)" if home else "")}],
                     [{"fact": t["fact_qtl"]}],
                     [{"fact": t["fact_km"]}] if t.get("fact_km") and not home else [{"text": "0 km", "muted": True}],
                     [{"fact": t["fact_expected"], "sub": _d(t.get("latest_date")) if i.get("estimator", "latest") == "latest"
                       else f"median of {i.get('days', 7)} days"}],
                     [{"fact": t["fact_net"]}],
                     [{"fact": t["fact_value"]}]] + ([] if no_home else [worth]))
    totals = [{"label": "Plan total", "fact": ids.get("total")}]
    if no_home:                                   # the zero that says why there is no home row
        totals.append({"label": f"Days {origin} reported in the window" if _label(env, ids["home_none"]).startswith("Days")
                       else f"{origin}'s rows of this produce", "fact": ids["home_none"]})
    else:
        totals += [{"label": f"All at {origin}", "fact": ids.get("home")},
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
    texts = driver_texts(i, ans.get("trucks", []))
    return {"title": f"Where the trucks go: {num(i.get('quantity_qtl'))} qtl {i.get('variety') or ''} "
                     f"{i.get('commodity', '')} from {origin}".replace("  ", " "),
            "head": ["", "to", "load", "road", "price used", "net per qtl", "load value"]
                    + ([] if no_home else ["days it beat home by more than the trip"]),
            "note": (f"{origin} has no price for this, so selling at home is not an option: every truck goes out, and "
                     f"there is no gain over home or track record to show." if no_home else None),
            "rows": rows, "totals": totals, "strips": strips,
            "share": {"label": texts["en-IN"]["label"], "text": texts["en-IN"]["text"], "by_language": texts}}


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
               ("max_quote_for_k", "Highest quote for your rule"), ("highest", "Highest quote meeting all rules"),
               # a rule that no quote can meet has no figure; the card shows what the tool counted instead
               ("free_wins", "Most days any quote can win"), ("rooms_total", "Room for freight, all days together"))
              if ids.get(key)]
    # the tool's own words when a rule cannot be met (they are a fact too, so the reply can cite them)
    why = ans.get("no_quote_reason") or _value(env, ids.get("break_even_none"))
    strips = [{"label": f"Each matched day at a quote of {rs(quote)}",
               "days": days,
               "legend": [{"kind": "won", "label": "trip wins", "fact": ids.get("wins")},
                          {"kind": "tie", "label": "tie", "fact": ids.get("ties")},
                          {"kind": "loss", "label": "trip loses", "fact": ids.get("losses")}]}] if days else []
    return {"title": f"Trip from {o} to {dest}, {num(i.get('quantity_qtl'))} qtl"
                     + (f", quote {rs(quote)}" if quote is not None else ""),
            "head": ["day", f"{o} price", f"{dest} price", "room for freight", "at your quote"],
            "note": why or None, "note_fact": (ids.get("no_quote") or ids.get("break_even_none")) if why else None,
            "rows": rows, "totals": totals, "strips": strips, "share": None}


def _compare(env: dict, ans: dict) -> dict:
    i = env.get("inputs", {})
    rows = [[[{"text": str(it["group"])}], [{"fact": it["fact"]}], [{"text": f"{it['reporting_days']} days", "muted": True}]]
            for it in ans.get("items", []) if it.get("fact")]
    for it in ans.get("other_labels", []):
        cmp = f"; {it['vs_top']} {ans['items'][0]['group']}" if it.get("vs_top") and ans.get("items") else ""
        rows.append([[{"text": f"{it['mandi']} (labelled '{it['variety']}', not ranked{cmp})", "muted": True}],
                     [{"fact": it["fact"]}], [{"text": f"{it['reporting_days']} days", "muted": True}]])
    return {"title": f"{ans.get('stat', '')} {i.get('variety') or ''} {i.get('commodity', '')} price by "
                     f"{ans.get('group_by', '')}".replace("  ", " "),
            "head": [ans.get("group_by", ""), ans.get("stat", ""), "reported"], "rows": rows, "totals": [],
            "strips": [], "share": None}
