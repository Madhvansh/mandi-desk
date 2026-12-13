"""design-best §10 rule fixture, through the real code path (CSV -> DuckDB -> plan_trucks)."""
import datetime as dt
import pytest
from conftest import make_store
from mandi_desk.rule import plan_trucks

D = [dt.date(2026, 12, 5) + dt.timedelta(days=i) for i in range(7)]
KM = {("H", "A"): 40, ("H", "B"): 60, ("H", "C"): 190, ("H", "D"): 100, ("H", "E"): 84, ("H", "F"): 60}

def fixture_prices(b_days=3):
    p = [("H", d, 1900) for d in D]
    for i, d in enumerate(D):
        if i == 2:
            p += [("A", d, 1950, "FAQ"), ("A", d, 2050, "Large")]
        else:
            p.append(("A", d, 2000))
    p += [("B", d, 2300) for d in D[:b_days]]
    p += [("C", d, 2600) for d in D]
    p += [("D", d, 1975) for d in D[:6]] + [("D", D[6], 20000)]
    p += [("E", d, 2025) for d in D]
    p += [("F", d, 2000) for d in D[:5]]
    return p

ARGS = dict(commodity="Onion", origin="H", quantity_qtl=230, variety="Red", truck_capacity_qtl=100,
            truck_cost_rs_per_km=80, max_km=150, max_trucks_per_mandi=1, commission_pct=4,
            commission_paid_by_seller=True, handling_rs_per_qtl=7, days=7, min_reporting_days=4,
            estimator="median", as_of="2026-12-11", close_call_rs_per_qtl=10)

@pytest.fixture(scope="module")
def fx(tmp_path_factory):
    return make_store(tmp_path_factory.mktemp("rule"), fixture_prices(), KM)

def plan(env):
    return sorted((t["mandi"], t["qtl"]) for t in env["answer"]["trucks"])

def test_plan_and_totals(fx):
    """The plan by hand. 230 qtl at home H, 100 qtl trucks, Rs 80 a km one way, 4% commission paid by the
    seller, Rs 7 a qtl handling, the median of the 7 days 5 to 11 Dec, at most one truck per mandi.
    Price (median) and net per qtl, net = price x 0.96 - 7:
      H 1900 -> 1817; A 2000 -> 1913 (on 7 Dec its two rows, 1950 and 2050, give 2000);
      D 1975 -> 1889 (its 20000 on the last day is dropped, more than 5x the trailing median);
      E 2025 -> 1937; F 2000 -> 1913. B is left out (3 of 7 days) and C is over 150 km.
    One truck to each mandi, net of freight:
      A (40 km):  100 x 1913 - 80 x 40  = 1,91,300 - 3,200 = 1,88,100
      E (84 km):  100 x 1937 - 80 x 84  = 1,93,700 - 6,720 = 1,86,980
      F (60 km):  100 x 1913 - 80 x 60  = 1,91,300 - 4,800 = 1,86,500
      D (100 km): 100 x 1889 - 80 x 100 = 1,88,900 - 8,000 = 1,80,900, less than 100 x 1817 = 1,81,700 at home.
    Best plan: A and E, and the last 30 qtl at home, 30 x 1817 = 54,510.
    Plan total 1,88,100 + 1,86,980 + 54,510 = 4,29,590. All at home 230 x 1817 = 4,17,910. Gain 11,680.
    The one-truck limit costs 1,120: a second truck to A instead of E would add 1,88,100 - 1,86,980."""
    env = plan_trucks(fx, ARGS)
    a = env["answer"]
    assert plan(env) == [("A", 100), ("E", 100), ("H", 30)]
    assert a["plan_total_rs"] == 429590
    assert a["home_total_rs"] == 417910 and a["gain_rs"] == 11680
    assert a["cap_cost_rs"] == 1120
    nets = {c["mandi"]: c["net_per_qtl"] for c in a["candidates"]}
    assert nets == {"H": 1817, "A": 1913, "D": 1889, "E": 1937, "F": 1913}

def test_exclusions(fx):
    env = plan_trucks(fx, ARGS)
    reasons = {e.get("mandi") or e.get("line"): e["reason"] for e in env["excluded"]}
    assert reasons["B"] == "reported on 3 of 7 days, needs 4"
    assert any("further than 150 km" in e["reason"] for e in env["excluded"])
    typo = [e for e in env["excluded"] if e.get("line")]
    assert len(typo) == 1 and "5x" in typo[0]["reason"]

def test_next_best_and_close_calls(fx):
    nb = {n["mandi"]: n for n in plan_trucks(fx, ARGS)["answer"]["next_best"]}
    assert nb["A"]["gap_rs_per_qtl"] == 16 and not nb["A"]["close_call"]
    assert nb["E"]["gap_rs_per_qtl"] == 4.8 and nb["E"]["close_call"]
    assert nb["H"]["gap_rs_per_qtl"] == 64

def test_commission_toggle(fx):
    env = plan_trucks(fx, {**ARGS, "commission_paid_by_seller": False})
    assert plan(env) == [("A", 100), ("E", 100), ("H", 30)] and env["answer"]["plan_total_rs"] == 447970

def test_distance_limit(fx):
    env = plan_trucks(fx, {**ARGS, "max_km": 70})
    assert plan(env) == [("A", 100), ("F", 100), ("H", 30)] and env["answer"]["plan_total_rs"] == 429110

def test_home_is_never_capped(tmp_path):
    s = make_store(tmp_path, [r for r in fixture_prices() if r[0] in ("H", "A", "D")],
                   {k: v for k, v in KM.items() if k[1] in ("A", "D")})
    env = plan_trucks(s, ARGS)
    assert plan(env) == [("A", 100), ("H", 30), ("H", 100)] and env["answer"]["plan_total_rs"] == 424310

def test_interview_change_b_gets_a_fourth_day(tmp_path):
    s = make_store(tmp_path, fixture_prices(b_days=4), KM)
    env = plan_trucks(s, ARGS)
    assert plan(env) == [("A", 100), ("B", 100), ("H", 30)] and env["answer"]["plan_total_rs"] == 457910

def test_invariants_and_facts_cover_numbers(fx):
    env = plan_trucks(fx, ARGS)
    vals = {f["value"] for f in env["facts"]}
    for n in (230, 100, 429590, 417910, 11680, 1120, 16, 4.8, 64):
        assert n in vals, n



def test_a_quote_week_with_a_silent_yard_says_when_it_last_and_next_reported(real):
    """Moving the README's quote to 5 to 11 Nov lands in Lasalgaon's Diwali closure: no day to test, and the
    refusal says when Lasalgaon last and next reported, so the manager can pick a week that can be tested."""
    from mandi_desk.rule import check_trip_quote
    r = check_trip_quote(real, {"commodity": "Onion", "origin": "Vinchur", "destination": "Lasalgaon", "quantity_qtl": 20,
                                "date_from": "2026-11-05", "date_to": "2026-11-11", "trip_cost_rs": 1400})
    assert r["answer"] is None
    assert r["reason"].endswith("Lasalgaon reported no Onion (last report before: 4 Nov 2026, next after: 13 Nov 2026))")
