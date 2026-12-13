"""Decision D8: when the home mandi has no price (it never trades the produce, or it did not report in the
window), selling at home is not an option. The plan sends every load to the other mandis in reach, never picks
another home, and says there is no gain over home and no track record against home. The normal path, where home
has a price, does not change (test_readme_examples.py pins it)."""
import io
import itertools

from openpyxl import load_workbook

from mandi_desk import server
from mandi_desk.export import lines_needed, render
from mandi_desk.rule import plan_trucks
from mandi_desk.solver import split_loads

TOMATO = {"commodity": "Tomato", "origin": "Lasalgaon", "quantity_qtl": 160, "truck_capacity_qtl": 70,
          "max_trucks_per_mandi": 1, "max_km": 150}


def test_tomato_from_an_onion_yard_gets_a_plan_with_no_home_row(real):
    e = plan_trucks(real, TOMATO)
    ans = e["answer"]
    assert [(t["mandi"], t["qtl"]) for t in ans["trucks"]] == [("Shrirampur", 70), ("Rahata", 70), ("Sangamner", 20)]
    assert ans["plan_total_rs"] == 127218 and ans["cap_cost_rs"] == 10782 and ans["runner_up"]["gap_rs"] == 284
    assert ans["home_total_rs"] is None and ans["gain_rs"] is None
    assert ans["track_record"] is None and ans["plan_replay"] is None
    assert ans["no_home_price"].startswith("Lasalgaon reports no Tomato at all in this data; selling at Lasalgaon is "
                                           "not an option in this plan")
    assert "Lasalgaon" not in [t["mandi"] for t in ans["trucks"]]
    zero = [f for f in e["facts"] if f["id"] == ans["fact_ids"]["home_none"]][0]
    assert zero["label"] == "Rows of Tomato that Lasalgaon has in this data" and zero["value"] == 0
    assert not any("Gain over selling everything at home" in f["label"] for f in e["facts"])
    assert any(a["about"] == "home" for a in e["assumptions"])


def test_the_plan_without_home_is_the_brute_force_best(real):
    """Every assignment of the three loads to the mandis compared (at most one each), none of them home."""
    e = plan_trucks(real, TOMATO)
    ans = e["answer"]
    net = {c["mandi"]: c["net_per_qtl"] for c in ans["candidates"]}
    km = {c["mandi"]: c["road_km"] for c in ans["candidates"]}
    assert "Lasalgaon" not in net
    loads = split_loads(160, 70)
    best = max(round(sum(q * net[m] - 80 * km[m] for m, q in zip(combo, loads)), 2)
               for combo in itertools.product(net, repeat=len(loads)) if len(set(combo)) == len(combo))
    assert abs(best - ans["plan_total_rs"]) < 0.01


def test_a_closed_home_yard_with_too_few_reports_elsewhere_says_how_to_plan(real):
    """10 Dec -> 10 Nov is the brief's 'change the month'. On 11 Nov Lasalgaon had been shut since 5 Nov (Diwali)
    and so had most yards: the refusal names who reported most and the setting that would plan from them."""
    e = plan_trucks(real, {**TOMATO, "commodity": "Onion", "variety": "Red", "as_of": "2026-11-11"})
    assert e["answer"] is None
    assert e["reason"].startswith("Lasalgaon has no Red Onion price in the 7 days to 11 Nov 2026 (its last Onion "
                                  "report before then: 4 Nov 2026), and no other mandi within 150 km reported on at "
                                  "least 4 of the 7 days")
    assert "(the most reports: Lasalgaon(Vinchur) 2 of 7 days" in e["reason"]
    assert e["reason"].endswith("set min_reporting_days to 2 to plan from those)")


def test_the_winning_days_rule_needs_a_home_price(real):
    e = plan_trucks(real, {**TOMATO, "min_winning_days": 2})
    assert e["answer"] is None and "winning-days rule compares each trip with selling at home" in e["reason"]


def test_card_excel_and_model_view_drop_home_and_say_why(real):
    e = server.result("plan_trucks", plan_trucks(real, TOMATO)).structured_content
    c = e["card"]
    assert c["note"].startswith("Lasalgaon has no price for this, so selling at home is not an option")
    assert len(c["head"]) == 7 and all(len(r) == 7 for r in c["rows"])
    assert [t["label"] for t in c["totals"]][:2] == ["Plan total", "Lasalgaon's rows of this produce"]
    ids = {f["id"] for f in e["facts"]}            # every number on the card is a fact
    refs = [p["fact"] for r in c["rows"] for cell in r for p in cell if "fact" in p] + [t["fact"] for t in c["totals"]]
    assert refs and all(r in ids for r in refs)
    assert c["strips"] == []
    view = server.model_view("plan_trucks", e)
    assert view["answer"]["no_home_price"].startswith("Lasalgaon reports no Tomato")
    assert "gain_rs" not in view["answer"] and "home_total_rs" not in view["answer"]
    monkey_store = server.store                  # the export reads its rows from the server's mandi://rows resource
    server.store = lambda: real
    try:
        rows_csv = server.price_rows(",".join(str(x) for x in lines_needed(e)))
    finally:
        server.store = monkey_store
    wb = load_workbook(io.BytesIO(render(e, rows_csv)))
    plan = wb["Plan"]
    labels = [plan.cell(r, 2).value for r in range(1, plan.max_row + 1)]
    assert "Plan total" in labels and not any(str(x).startswith("Everything sold at") for x in labels if x)
    assert any("no home row and no gain" in str(plan.cell(r, 1).value or "") for r in range(1, plan.max_row + 1))


def test_a_yard_left_out_says_what_it_did_report_under_another_label(real):
    """13 Dec: the tomato plan said of Junnar(Narayangaon) "reported on 0 of 7 days", though it reported tomato on
    6 of the 7, labelled Local while the plan read Other. Local and Other are separate price series, so the plan
    does not pool them (decision D7, rejected on the data); the reason now says what the yard did report."""
    e = plan_trucks(real, TOMATO)
    why = {x["mandi"]: x["reason"] for x in e["excluded"]}
    days = real.q("SELECT count(DISTINCT d) FROM rows WHERE mandi = 'Junnar(Narayangaon)' AND commodity = 'Tomato' "
                  "AND variety = 'Local' AND d >= DATE '2026-12-05' AND d <= DATE '2026-12-11'")[0][0]
    assert days == 6
    assert why["Junnar(Narayangaon)"] == ("reported Other Tomato on 0 of 7 days, needs 4; it reported Tomato labelled "
                                         "Local on 6 days, a separate price series (name that variety to plan with it)")
    assert why["Lasalgaon(Vinchur)"] == "reported on 0 of 7 days, needs 4"      # no tomato there under any label
    assert e["answer"]["plan_total_rs"] == 127218                               # wording only: the plan is the same


def test_with_no_variety_named_the_plan_reads_the_label_of_the_managers_own_yard(real):
    """Found by an outside review on 13 Dec, 15:58. Tomato at Mumbai, no variety named: the default was the label
    most reported in reach (Local, 31 yard-days against 14). Mumbai reported only Other, so the plan found no home
    price and sent the load 133.5 km to Pune(Pimpri) for ₹15,180, when Mumbai's own price gave ₹26,860 at home.
    A label the home yard does not use is not a missing home price: the lot sells at home under the yard's label."""
    from mandi_desk import numbers
    ask = {"commodity": "Tomato", "origin": "Mumbai", "quantity_qtl": 20, "max_km": 150}
    e = plan_trucks(real, ask)
    a = e["answer"]
    assert [(t["qtl"], t["mandi"]) for t in a["trucks"]] == [(20, "Mumbai")]
    assert a["plan_total_rs"] == a["home_total_rs"] == 20 * (1350 - 7) == 26860 and a["gain_rs"] == 0
    note = e["facts"][-1]
    assert note["unit"] == "text" and note["value"] == a["variety_note"] and note["id"] == str(len(e["facts"]))
    assert "Mumbai itself reported Tomato as Other on 6 of the 7 days" in note["value"]
    assert "never as Local" in note["value"] and "(31 yard-days against 14)" in note["value"]
    assert server.model_view("plan_trucks", e)["answer"]["variety_note"] == note["value"]      # the model is told
    facts = {"A" + f["id"]: f for f in e["facts"]}
    said = (f"I read your tomatoes as Other, the label Mumbai itself reported on 6 of the 7 days; Local is more "
            f"common nearby, 31 yard-days against 14 [A{note['id']}].")
    assert numbers.check(said, facts, {20.0, 150.0}).clean                                       # and can say it

    named = plan_trucks(real, {**ask, "variety": "Local"})["answer"]                             # a named label is kept
    assert [(t["qtl"], t["mandi"]) for t in named["trucks"]] == [(20, "Pune(Pimpri)")]
    assert named["plan_total_rs"] == 15180 and named["gain_rs"] is None and "variety_note" not in named
    assert "variety_note" not in plan_trucks(real, TOMATO)["answer"]                             # no tomato at home: as before
