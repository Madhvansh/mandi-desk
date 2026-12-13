"""Cards: what the page draws beside the reply. Every number on a card must be a fact of the same answer."""
import collections
import re

from mandi_desk import server
from mandi_desk.rule import check_trip_quote, plan_trucks
from mandi_desk.tools import compare_prices

Q2 = {"commodity": "Onion", "origin": "Lasalgaon", "quantity_qtl": 160, "truck_capacity_qtl": 70,
      "max_trucks_per_mandi": 1, "variety": "Red", "as_of": "2026-12-11"}


def structured(tool, env, args):
    return server.result(tool, env, args).structured_content


def fact_refs(card):
    refs = []
    for row in card["rows"]:
        refs += [p["fact"] for cell in row for p in cell if "fact" in p]
    refs += [t["fact"] for t in card["totals"]]
    for s in card["strips"]:
        refs += [l["fact"] for l in s.get("legend", []) + s.get("foot", []) if l.get("fact")]
    return refs


def test_plan_card_is_made_of_facts(real):
    env = structured("plan_trucks", plan_trucks(real, Q2), Q2)
    card, facts = env["card"], {f["id"]: f for f in env["facts"]}
    assert [r[1][0]["text"] for r in card["rows"]] == ["Nashik", "Sinner", "Lasalgaon (home)"]
    refs = fact_refs(card)
    assert refs and all(r in facts for r in refs)
    tot = {t["label"]: facts[t["fact"]]["value"] for t in card["totals"]}
    assert tot["Plan total"] == 350964 and tot["All at Lasalgaon"] == 334880 and tot["Gain"] == 16084
    assert tot["The one-per-mandi limit costs"] == 2828 and tot["Next best plan is behind by"] == 288
    one, whole = card["strips"]
    assert len(one["days"]) == 34 and len(whole["days"]) == 32
    for s in (one, whole):           # each legend count is the number of cells of that colour
        seen = collections.Counter(d["kind"] for d in s["days"])
        for l in s["legend"]:
            assert facts[l["fact"]]["value"] == seen.get(l["kind"], 0), l
    assert facts[whole["foot"][0]["fact"]]["value"] == -216918 and whole["foot"][0]["tone"] == "bad"


def test_driver_text_uses_only_tool_values(real):
    env = structured("plan_trucks", plan_trucks(real, Q2), Q2)
    text = env["card"]["share"]["text"]
    allowed = {float(f["value"]) for f in env["facts"] if isinstance(f["value"], (int, float))}
    for t in env["answer"]["trucks"]:
        allowed |= {float(t["latest_price"]), float(t["qtl"]), float(t["road_km"])}
    allowed |= {10.0, 11.0}                                    # day numbers of the dates written in it
    for tok in re.findall(r"\d[\d,]*(?:\.\d+)?", text):
        assert float(tok.replace(",", "")) in allowed, tok
    assert "Truck 3: sell 20 qtl here at Lasalgaon." in text and "Phone the mandi before loading" in text
    assert "Nashik, 70 qtl, 56.8 km" in text


def test_quote_card_strip_matches_the_counts(real):
    a = {"commodity": "Onion", "origin": "Vinchur", "destination": "Lasalgaon", "quantity_qtl": 20,
         "trip_cost_rs": 1400, "date_from": "2026-12-05", "date_to": "2026-12-11"}
    env = structured("check_trip_quote", check_trip_quote(real, a), a)
    card, facts = env["card"], {f["id"]: f for f in env["facts"]}
    assert all(r in facts for r in fact_refs(card))
    seen = collections.Counter(d["kind"] for d in card["strips"][0]["days"])
    for l in card["strips"][0]["legend"]:
        assert facts[l["fact"]]["value"] == seen.get(l["kind"], 0)
    assert facts[card["strips"][0]["legend"][0]["fact"]]["value"] == env["answer"]["wins"]


def test_compare_card_shows_other_label_yards(real):
    a = {"commodity": "Tomato", "date_from": "2026-11-01", "date_to": "2026-11-30", "limit": 3}
    env = structured("compare_prices", compare_prices(real, a), a)
    texts = [r[0][0]["text"] for r in env["card"]["rows"]]
    assert texts[0] == "Panvel" and any(t.startswith("Kamthi (labelled 'Local'") for t in texts)


def test_card_never_reaches_the_model(real):
    r = server.result("plan_trucks", plan_trucks(real, Q2), Q2)
    assert '"card"' not in r.content[0].text and "fact_ids" not in r.content[0].text


def test_drivers_message_in_three_languages_carries_the_same_numbers(real):
    env = structured("plan_trucks", plan_trucks(real, Q2), Q2)
    by = env["card"]["share"]["by_language"]
    assert set(by) == {"en-IN", "hi-IN", "mr-IN"}
    nums = {lang: sorted(re.findall(r"\d[\d,]*(?:\.\d+)?", v["text"])) for lang, v in by.items()}
    assert nums["en-IN"] == nums["hi-IN"] == nums["mr-IN"]
    assert "गाडी 3: 20 क्विंटल इथेच Lasalgaon येथे विका." in by["mr-IN"]["text"]
    assert "ट्रक 1: Nashik, 70 क्विंटल, 56.8 किमी।" in by["hi-IN"]["text"]


def test_price_used_says_median_under_the_median_estimator(real):
    a = {**Q2, "estimator": "median"}
    env = structured("plan_trucks", plan_trucks(real, a), a)
    subs = {r[4][0].get("sub") for r in env["card"]["rows"]}
    assert subs == {"median of 7 days"}
    env = structured("plan_trucks", plan_trucks(real, Q2), Q2)
    assert {r[4][0].get("sub") for r in env["card"]["rows"]} == {"11 Dec"}
