"""Real-data literals, each checked against the CSV by hand (SPEC §1, §6, §18)."""
from mandi_desk.rule import plan_trucks, check_trip_quote
from mandi_desk.tools import get_prices, compare_prices

def test_q1_lookup(real):
    env = get_prices(real, {"commodity": "kanda", "market": "Lasalgaon", "date": "2026-12-10", "variety": "Red"})
    row = env["answer"]["rows"][0]
    assert (row["line"], row["modal"], row["min"], row["max"]) == (26148, 2300, 700, 2880)

def test_vinchur_line_on_10_nov(real):
    env = get_prices(real, {"commodity": "Onion", "market": "Vinchur", "date": "2026-11-10"})
    assert 22512 in [r["line"] for r in env["answer"]["rows"]]

def test_q2_plan(real):
    a = plan_trucks(real, {"commodity": "Onion", "origin": "Lasalgaon", "quantity_qtl": 160,
                           "max_trucks_per_mandi": 1, "variety": "Red"})["answer"]
    assert a["plan"] == [{"mandi": "Nashik", "qtl": 70}, {"mandi": "Sinner", "qtl": 70}, {"mandi": "Lasalgaon", "qtl": 20}]
    assert (a["plan_total_rs"], a["home_total_rs"], a["gain_rs"]) == (350964, 334880, 16084)
    sinner = [t for t in a["trucks"] if t["mandi"] == "Sinner"][0]
    assert (sinner["trip_cost_rs"], sinner["break_even_rs_per_qtl"], sinner["matched_wins"], sinner["matched_days"]) == (3872, 56, 3, 5)

def test_q2_strict_labels(real):
    a = plan_trucks(real, {"commodity": "Onion", "origin": "Lasalgaon", "quantity_qtl": 160, "max_trucks_per_mandi": 1,
                           "variety": "Red", "strict_variety": True})["answer"]
    assert [p["mandi"] for p in a["plan"]] == ["Sinner", "Kopargaon", "Lasalgaon"] and a["gain_rs"] == 9452

def test_quote_vinchur_week(real):
    a = check_trip_quote(real, {"commodity": "Onion", "origin": "Vinchur", "destination": "Lasalgaon", "quantity_qtl": 20,
                                "trip_cost_rs": 1400, "date_from": "2026-12-05", "date_to": "2026-12-11",
                                "min_winning_days": 3, "variety": "Red"})["answer"]
    assert a["rooms_rs"] == [0, 3000, 2000, 1000, -2000, 0]
    assert (a["wins"], a["ties"], a["losses"], a["max_quote_for_k_rs"], a["break_even_quote_rs"]) == (2, 0, 4, 999, 666)

def test_quote_other_week_and_units(real):
    base = {"commodity": "Onion", "origin": "Vinchur", "destination": "Lasalgaon", "quantity_qtl": 20, "variety": "Red",
            "date_from": "2026-11-28", "date_to": "2026-12-04"}
    a = check_trip_quote(real, {**base, "trip_cost_rs": 1400})["answer"]
    assert a["rooms_rs"] == [10000, 4000, 1500, 1500, 20] and a["wins"] == 4
    b = check_trip_quote(real, {**base, "trip_cost_rs_per_qtl": 70})["answer"]
    assert b["wins"] == a["wins"] and b["quote_rs"] == 1400
    both = check_trip_quote(real, {**base, "trip_cost_rs": 1400, "trip_cost_rs_per_qtl": 70})
    assert both["answer"] is None

def test_quote_tie_rule(real):
    a = check_trip_quote(real, {"commodity": "Onion", "origin": "Vinchur", "destination": "Lasalgaon", "quantity_qtl": 20,
                                "trip_cost_rs": 1000, "date_from": "2026-12-05", "date_to": "2026-12-11", "variety": "Red"})["answer"]
    assert (a["wins"], a["ties"]) == (2, 1)

def test_tomato_from_lasalgaon_never_moves_home(real):
    """Lasalgaon has no tomato. Decision D8: the plan uses the other mandis and says home has no price; it never
    treats another mandi as home (no home total, no gain)."""
    env = plan_trucks(real, {"commodity": "Tomato", "origin": "Lasalgaon", "quantity_qtl": 100})
    ans = env["answer"]
    assert ans["no_home_price"].startswith("Lasalgaon reports no Tomato") and ans["home_total_rs"] is None
    assert ans["gain_rs"] is None and "Lasalgaon" not in {t["mandi"] for t in ans["trucks"]}

def test_compare_tomato_november(real):
    items = compare_prices(real, {"commodity": "Tomato", "date_from": "2026-11-01", "date_to": "2026-11-30", "limit": 3})["answer"]["items"]
    assert items[0]["group"] == "Panvel" and items[0]["value"] == 2250


def test_origin_without_coordinates_names_the_covered_districts(real):
    from mandi_desk import rule
    r = rule.plan_trucks(real, {"commodity": "Onion", "origin": "Akola", "quantity_qtl": 100})
    assert r["answer"] is None and "no mandi in Akola district has road distances" in r["reason"]
    assert "Nashik" in r["reason"]


def test_town_name_reads_as_its_apmc_and_says_so(real):
    from mandi_desk import tools as t
    r = t.get_prices(real, {"commodity": "Onion", "market": "Deola", "date": "2026-12-10"})
    notes = [a for a in r["assumptions"] if a["about"] == "mandi name"]
    assert r["resolved"]["market"] == "Deola -> Devala" and "Deola (Shri Rameshwar, private)" in notes[0]["other"]


def test_mandi_under_two_district_names_takes_its_latest(real):
    assert real.mandis["Kalyan"]["district"] == "Thane"      # Agmarknet listed Kalyan APMC under Palghar to 1 Sep


def test_winning_days_rule_applies_to_the_track_record(real):
    """Found by the second implementation: the one-truck replay ignored the manager's rule."""
    a = plan_trucks(real, {"commodity": "Onion", "origin": "Lasalgaon", "quantity_qtl": 100, "variety": "Red",
                           "max_trucks_per_mandi": 1, "min_winning_days": 3})["answer"]
    tr = a["track_record"]
    assert [tr[k] for k in ("decision_days", "skipped", "stayed_home", "won", "not_ahead", "no_report")] == [34, 2, 28, 0, 3, 1]
    assert tr["mean_gain"] == -56.26


def test_quote_without_a_shared_day_says_why(real):
    """Found by the second implementation: no shared reporting day returned an empty answer."""
    env = check_trip_quote(real, {"commodity": "Onion", "origin": "Lasalgaon", "destination": "Nashik", "quantity_qtl": 20,
                                  "trip_cost_rs": 1400, "date_from": "2026-11-01", "date_to": "2026-11-30", "variety": "Red"})
    assert env["answer"] is None and "Nashik reported Unhali on 16 days" in env["reason"]


def test_price_drop_margin_counts_partial_moves(real):
    """The plan changes when Nashik falls Rs 22.8/qtl (the 20 qtl remainder goes home), long before Nashik drops out."""
    a = plan_trucks(real, {"commodity": "Onion", "origin": "Lasalgaon", "quantity_qtl": 160, "variety": "Red",
                           "estimator": "median"})["answer"]
    nb = {x["mandi"]: x for x in a["next_best"]}
    assert (nb["Nashik"]["drop_margin_rs_per_qtl"], nb["Nashik"]["gap_rs_per_qtl"]) == (22.8, 164.8)


def test_price_drop_margin_is_in_price_terms_when_the_seller_pays_commission(real):
    """Found by the second implementation: with 4% seller-paid commission a price fall of d cuts net by 0.96 d."""
    a = plan_trucks(real, {"commodity": "Onion", "origin": "Lasalgaon", "quantity_qtl": 100, "variety": "Red",
                           "commission_paid_by_seller": True, "truck_capacity_qtl": 100, "max_km": 80})["answer"]
    nb = {x["mandi"]: x for x in a["next_best"]}
    assert nb["Nashik"]["drop_margin_rs_per_qtl"] == 43


def test_compare_names_yards_that_use_another_label(real):
    """Found by the second implementation: with no variety named, Kamthi (tomato labelled 'Local', median
    Rs 2,350 in November) was silently left out of a ranking of 'Other'-labelled yards."""
    a = compare_prices(real, {"commodity": "Tomato", "date_from": "2026-11-01", "date_to": "2026-11-30", "limit": 3})["answer"]
    assert a["items"][0]["group"] == "Panvel"
    assert (a["other_labels"][0]["mandi"], a["other_labels"][0]["variety"], a["other_labels"][0]["value"]) == ("Kamthi", "Local", 2350)


def test_not_ranked_yards_carry_the_comparison_with_the_top(real):
    """A model once wrote that Amrawati (Rs 1,700, not ranked) 'was higher than' Panvel (Rs 2,250). The tool now
    states each comparison itself, and counts the yards that really paid more than the top of the ranking."""
    e = compare_prices(real, {"commodity": "Tomato", "date_from": "2026-11-01", "date_to": "2026-11-30", "limit": 10})
    a = e["answer"]
    by = {i["mandi"]: i for i in a["other_labels"]}
    assert by["Kamthi"]["vs_top"] == "above" and by["Amrawati(Frui & Veg. Market)"]["vs_top"] == "below"
    assert all((i["value"] > 2250) == (i["vs_top"] == "above") for i in a["other_labels"])
    fact = {f["id"]: f for f in e["facts"]}[by["Amrawati(Frui & Veg. Market)"]["fact"]]
    assert "below the top ranked, Panvel" in fact["label"]
    above = [f for f in e["facts"] if f["label"].startswith("Of those, mandis whose")]
    assert len(above) == 1 and above[0]["value"] == 1 and above[0]["label"].endswith(": Kamthi")


def test_an_absent_variety_is_a_fact_not_a_silent_swap(real):
    """Asked for summer (Unhali) onion at Lasalgaon on 10 Dec, the tool shows the Red row it has; the reply must not
    pass Rs 2,300 off as Unhali, so the absence is a fact the model sees and can cite."""
    from mandi_desk.server import model_view
    e = get_prices(real, {"commodity": "Onion", "market": "Lasalgaon", "variety": "Unhali", "date": "2026-12-10"})
    assert e["answer"]["asked_variety_not_reported"] == "Unhali"
    assert [r["variety"] for r in e["answer"]["rows"]] == ["Red"]
    zero = [f for f in e["facts"] if f["label"].startswith("Rows labelled Unhali that Lasalgaon reported for 10 Dec 2026")]
    assert len(zero) == 1 and zero[0]["value"] == 0
    assert model_view("get_prices", e)["answer"]["asked_variety_not_reported"] == "Unhali"
    e = get_prices(real, {"commodity": "Onion", "market": "Lasalgaon", "variety": "Red", "date": "2026-12-10"})
    assert "asked_variety_not_reported" not in e["answer"]


def test_a_refusal_points_to_the_nearest_yards_that_reported(real):
    """Brief B27 changes one detail of an example. Tomato at Lasalgaon (an onion-only yard) and Lasalgaon on 10 Nov
    (no reports from 5 to 12 Nov, the Diwali gap) have no rows; the refusal says so and names the nearest yards that
    did report, nearest by road first, so the next question has somewhere to go. The reason is the refusal's one
    fact, so a reply can cite it."""
    r = get_prices(real, {"commodity": "Tomato", "market": "Lasalgaon", "date": "2026-12-10"})
    assert r["answer"] is None
    assert r["reason"].startswith("Lasalgaon reports no Tomato at all in this data (it reports Onion); the nearest "
                                  "mandis that reported Tomato on 10 Dec 2026: Pimpalgaon Baswant, Nashik")
    r = get_prices(real, {"commodity": "Onion", "market": "Lasalgaon", "variety": "Red", "date": "2026-11-10"})
    assert r["reason"].startswith("Lasalgaon has no Onion rows on 10 Nov 2026 (last report before: 4 Nov 2026, "
                                  "next after: 13 Nov 2026); the nearest mandis that reported Onion on 10 Nov 2026: "
                                  "Lasalgaon(Vinchur)")
    assert [(f["id"], f["unit"], f["value"]) for f in r["facts"]] == [("1", "text", r["reason"])]
