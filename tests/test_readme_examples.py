"""Brief B22: 'Give us three questions to try and the expected result for each.' Every figure the README states
for its examples is recomputed here from the tools, formatted as the README writes it, and must appear there,
so the README cannot drift from the code."""
import pathlib

import pytest

from mandi_desk.fmt import rs
from mandi_desk.rule import check_trip_quote, plan_trucks
from mandi_desk.tools import compare_prices, dataset_info, get_prices

README = (pathlib.Path(__file__).resolve().parents[1] / "README.md").read_text(encoding="utf-8")


def fact(e, start):
    hits = [f["value"] for f in e["facts"] if f["label"].startswith(start)]
    assert len(hits) == 1, (start, hits)
    return hits[0]


def has(*parts):
    for p in parts:
        assert p in README, f"README does not say: {p}"


def test_q1_lookup(real):
    e = get_prices(real, {"commodity": "Onion", "market": "Lasalgaon", "variety": "Red", "date": "2026-12-10"})
    (row,) = [r for r in e["answer"]["rows"] if r["variety"] == "Red"]
    (line,) = e["lines_used"]
    has(f"{rs(row['modal'])} a quintal", f"{rs(row['min'])} to {rs(row['max'])}", f"line {line} of",
        f"sed -n '{line}p' data/prices.csv")


def test_q2_plan_and_its_track_record(real):
    e = plan_trucks(real, {"commodity": "Onion", "origin": "Lasalgaon", "quantity_qtl": 160, "truck_capacity_qtl": 70,
                           "max_trucks_per_mandi": 1, "max_km": 150, "variety": "Red"})
    a = e["answer"]
    for n, t in enumerate(a["trucks"], 1):
        if t["mandi"] == "Lasalgaon":
            has(f"| — | {t['qtl']} qtl | Lasalgaon (sold at home) | — |")
        else:
            has(f"| {n} | {t['qtl']} qtl | {t['mandi']} | {t['road_km']} km |")
    has(f"{rs(a['plan_total_rs'])} against {rs(a['home_total_rs'])}", f"so {rs(a['gain_rs'])} more",
        f"rule costs {rs(a['cap_cost_rs'])}", f"({fact(e, 'Mandis compared')} here,")
    days = fact(e, "Track record: decision days")
    went = fact(e, "Track record (one full truck): days it went to another mandi")
    won = fact(e, "Track record (one full truck): went and beat home")
    with_result = days - fact(e, "Track record (one full truck): skipped") - fact(e, "Track record (one full truck): went to a mandi that did not report")
    mean = fact(e, "Track record (one full truck): mean gain")
    fp_days = fact(e, "Track record (this full plan")
    fp_total = fact(e, "Track record (full plan): total gain")
    line = fact(e, "Close-call line")
    assert mean < 0 and fp_total < 0                      # the README words both as losses ("less")
    has(f"went out on {went} of {days} decision days", f"beat home by more than {rs(line)} a quintal on {won};",
        f"averaged over the {with_result} days with a result", f"it made {rs(-mean)} a quintal less",
        f"replayed over {fp_days} days, would have made {rs(-fp_total)} less")


def test_q2_with_one_detail_changed_plans_without_home(real):
    """Decision D8: the README's 'change one detail' line, tomato from Lasalgaon (an onion-only yard)."""
    e = plan_trucks(real, {"commodity": "Tomato", "origin": "Lasalgaon", "quantity_qtl": 160, "truck_capacity_qtl": 70,
                           "max_trucks_per_mandi": 1, "max_km": 150})
    a = e["answer"]
    has(f"({', '.join(t['mandi'] for t in a['trucks'])}, {rs(a['plan_total_rs'])} in all)")
    assert a["gain_rs"] is None and a["no_home_price"].startswith("Lasalgaon reports no Tomato")


def test_q3_the_data_cannot_answer(real):
    info = dataset_info(real, {})["answer"]
    assert any("arrival" in str(m).lower() for m in info["not_in_data"])
    has("The data holds prices, not arrival quantities.")


def test_transporters_quote(real):
    e = check_trip_quote(real, {"commodity": "Onion", "origin": "Vinchur", "destination": "Lasalgaon", "quantity_qtl": 20,
                                "trip_cost_rs": 1400, "date_from": "2026-12-05", "date_to": "2026-12-11"})
    a = e["answer"]
    has(f"On {a['wins']} of the {len(a['matched_dates'])} days both yards reported",
        f"break-even quote over those days is {rs(a['break_even_quote_rs'])}")


def test_transporters_quote_with_a_rule_no_quote_can_meet(real):
    e = check_trip_quote(real, {"commodity": "Onion", "origin": "Vinchur", "destination": "Lasalgaon", "quantity_qtl": 20,
                                "trip_cost_rs": 1400, "date_from": "2026-12-05", "date_to": "2026-12-11",
                                "min_winning_days": 4})
    a = e["answer"]
    assert a["rules_state"] == "impossible" and a.get("highest_quote_rs") is None
    free_wins = fact(e, "Days Lasalgaon paid more than")
    has("highest quote that wins on at least 4 of those days", "There is none",
        f"on only {free_wins} of the {len(a['matched_dates'])} days, so even a free trip wins on {free_wins}")


def test_q1_with_the_date_changed_is_a_no_with_its_last_and_next_report(real):
    """README: change the date of question 1 to 10 Nov 2026 and the answer is no."""
    from mandi_desk.tools import get_prices
    e = get_prices(real, {"commodity": "Onion", "market": "Lasalgaon", "variety": "Red", "date": "2026-11-10"})
    assert e["answer"] is None
    assert "(last report before: 4 Nov 2026, next after: 13 Nov 2026)" in e["reason"]
    days = {d for (d,) in real.q("SELECT DISTINCT d FROM rows WHERE mandi = 'Lasalgaon' AND d BETWEEN '2026-11-05' AND '2026-11-12'")}
    assert days == set()                                   # nothing from 5 to 12 Nov
    readme = README
    shown = readme.split("To check the no against the data")[1].split("```bash\n")[1].split("\n```")[0]
    assert e["checks"][0]["cmd"] == shown and e["checks"][0]["prints"] == 0     # the README shows the receipt's own line
    text = (pathlib.Path(__file__).resolve().parents[1] / "data" / "prices.csv").read_text(encoding="utf-8")
    first = [ln for ln in text.splitlines() if ",APMC Lasalgaon,Onion," in ln or ",Lasalgaon APMC,Onion," in ln]
    assert sum(",2026-11-10," in ln for ln in first) == 0 and sum(",2026-11-04," in ln for ln in first) == 2


def test_q2_with_the_origin_changed_the_same_rule_has_paid(real):
    """README: the same question from Yeola, where the rule's own 60-day record is a gain, not a loss."""
    e = plan_trucks(real, {"commodity": "Onion", "origin": "Yeola", "quantity_qtl": 160, "truck_capacity_qtl": 70,
                           "max_trucks_per_mandi": 1, "max_km": 150, "variety": "Red"})
    a = e["answer"]
    names = [t["mandi"] for t in a["trucks"]]
    fp_days = fact(e, "Track record (this full plan")
    fp_total = fact(e, "Track record (full plan): total gain")
    assert fp_total > 0                                    # the README words it as a gain ("more")
    has(f"The trucks go to {names[0]}, {names[1]} and {names[2]} ({rs(a['gain_rs'])} more than selling at Yeola)",
        f"replayed over {fp_days} days, the plan would have made {rs(fp_total)} more")


def test_group_comparison(real):
    """Brief: 'At least one example question should compare groups or summarize multiple records.'"""
    e = compare_prices(real, {"commodity": "Onion", "variety": "Red", "date_from": "2026-11-01", "date_to": "2026-11-30"})
    first, second, third, fourth = e["answer"]["items"][:4]
    assert third["value"] == fourth["value"] and {third["group"], fourth["group"]} == {"Nagpur", "Pimpalgaon Baswant"}
    has(f"{first['group']} {rs(first['value'])} ({first['reporting_days']} days reported)",
        f"{second['group']} {rs(second['value'])} ({second['reporting_days']} days)",
        f"then Nagpur and Pimpalgaon Baswant at {rs(third['value'])}")
