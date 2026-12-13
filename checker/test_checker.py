"""Comprehensive pytest suite for Mandi Desk independent checker (Lane G1).

Run with:
    python -I -m pytest checker/test_checker.py -v
"""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal
import json
import math
from pathlib import Path
import random
import subprocess
import sys

import pandas as pd
import pytest

CHECKER_DIR = Path(__file__).resolve().parent
if str(CHECKER_DIR) not in sys.path:
    sys.path.insert(0, str(CHECKER_DIR))

import check_answer as ca
import number_check as nc


@pytest.fixture(scope="module")
def real_ds() -> ca.MandiDataset:
    return ca.load_dataset()


@pytest.fixture(scope="module")
def real_aliases() -> dict[str, set[str]]:
    return nc.load_mandi_aliases()


# =============================================================================
# 1. Acceptance Numbers on Real Data
# =============================================================================


class TestAcceptanceRealData:
    def test_dataset_info_counts_and_digests(self, real_ds: ca.MandiDataset) -> None:
        info = ca.check("dataset_info", {}, dataset=real_ds)
        assert info["answer_null"] is False
        assert info["raw_rows"] == 26354
        assert info["dedup_rows"] == 22623
        assert info["removed_duplicates"] == 3731
        assert info["removed_by_month"] == {
            "2026-06": 57,
            "2026-08": 3228,
            "2026-09": 384,
            "2026-10": 62,
        }
        assert info["unmapped_rows"] == 0
        assert info["raw_markets"] == 212
        assert info["mandis"] == 114
        assert info["geocoded_mandis"] == 73
        assert info["distance_pairs"] == 5329
        assert info["aliases"] == 76
        assert info["date_min"] == "2026-06-01"
        assert info["date_max"] == "2026-12-11"
        assert info["lasalgaon_open_days"] == {"reported": 149, "nashik_open_days": 154}
        assert info["sha256"]["prices.csv"].startswith("c336ada8")
        assert info["sha256"]["markets.csv"].startswith("f72c6f5e")
        assert info["sha256"]["distances.csv"].startswith("153c6b10")
        assert info["sha256"]["aliases.csv"].startswith("dfefeaf2")
        missing_keys = {m["missing"] for m in info["missing_data"]}
        assert "arrival_quantities" in missing_keys

    def test_q1_lasalgaon_red_onion_10_dec(self, real_ds: ca.MandiDataset) -> None:
        res = ca.check(
            "get_prices",
            {"commodity": "Onion", "market": "Lasalgaon", "date": "2026-12-10", "variety": "Red"},
            dataset=real_ds,
        )
        assert res["answer_null"] is False
        assert len(res["rows"]) == 1
        row = res["rows"][0]
        assert row["line"] == 26148
        assert row["modal_price"] == 2300
        assert row["variety"] == "Red"
        assert row["grade"] == "Local"
        assert res["lines"] == [26148]

    def test_get_prices_pole_fallback_and_strict(self, real_ds: ca.MandiDataset) -> None:
        # Pimpalgaon Baswant only publishes 'Pole' for the new red crop
        res = ca.check(
            "get_prices",
            {"commodity": "Onion", "market": "Pimpalgaon Baswant", "date": "2026-12-11", "variety": "Red"},
            dataset=real_ds,
        )
        assert res["answer_null"] is False
        assert res["pole_fallback_used"] is True
        assert all(r["variety"] == "Pole" for r in res["rows"])
        assert any(a["about"] == "variety" for a in res["assumptions"])

        res_strict = ca.check(
            "get_prices",
            {
                "commodity": "Onion",
                "market": "Pimpalgaon Baswant",
                "date": "2026-12-11",
                "variety": "Red",
                "strict_variety": True,
            },
            dataset=real_ds,
        )
        assert res_strict["answer_null"] is True

    def test_q2_plan_trucks_grouped_and_strict(self, real_ds: ca.MandiDataset) -> None:
        res = ca.check(
            "plan_trucks",
            {
                "commodity": "Onion",
                "origin": "Lasalgaon",
                "variety": "Red",
                "quantity_qtl": 160,
                "truck_capacity_qtl": 70,
                "max_trucks_per_mandi": 1,
                "max_km": 150,
                "as_of": "2026-12-11",
                "estimator": "latest",
            },
            dataset=real_ds,
        )
        assert res["answer_null"] is False
        assert res["plan"] == [
            {"mandi": "Nashik", "qtl": 70},
            {"mandi": "Sinner", "qtl": 70},
            {"mandi": "Lasalgaon", "qtl": 20},
        ]
        assert res["plan_total_rs"] == 350964
        assert res["home_total_rs"] == 334880
        assert res["gain_rs"] == 16084
        assert res["cap_cost_rs"] == 2828  # 2x70 Nashik + 20 Lasalgaon = 353792 -> diff 2828
        assert res["n_candidates"] == 21

        # Per away truck (R1): Sinner & Nashik
        by_m = {t["mandi"]: t for t in res["per_truck"]}
        sinner = by_m["Sinner"]
        assert sinner["trip_cost_rs"] == 3872
        assert sinner["break_even_rs_per_qtl"] == 56
        assert sinner["matched_wins"] == 3
        assert sinner["matched_days"] == 5
        assert sinner["matched_dates"] == [
            "2026-12-07",
            "2026-12-08",
            "2026-12-09",
            "2026-12-10",
            "2026-12-11",
        ]
        nashik = by_m["Nashik"]
        assert nashik["trip_cost_rs"] == 4544
        assert nashik["break_even_rs_per_qtl"] == 65
        assert nashik["matched_wins"] == 4
        assert nashik["matched_days"] == 6

        # Strict labels (exclude Pole -> drops Nashik and Pimpalgaon Baswant)
        res_strict = ca.check(
            "plan_trucks",
            {
                "commodity": "Onion",
                "origin": "Lasalgaon",
                "variety": "Red",
                "strict_variety": True,
                "quantity_qtl": 160,
                "truck_capacity_qtl": 70,
                "max_trucks_per_mandi": 1,
                "max_km": 150,
                "as_of": "2026-12-11",
                "estimator": "latest",
                "include_track_record": False,
            },
            dataset=real_ds,
        )
        assert res_strict["plan"] == [
            {"mandi": "Sinner", "qtl": 70},
            {"mandi": "Kopargaon", "qtl": 70},
            {"mandi": "Lasalgaon", "qtl": 20},
        ]
        assert res_strict["gain_rs"] == 9452
        assert res_strict["n_candidates"] == 19

    def test_track_record_spec_s6_and_full_plan_s18_2(self, real_ds: ca.MandiDataset) -> None:
        tr = ca.check(
            "track_record",
            {
                "commodity": "Onion",
                "origin": "Lasalgaon",
                "variety": "Red",
                "quantity_qtl": 160,
                "truck_capacity_qtl": 70,
                "max_trucks_per_mandi": 1,
                "max_km": 150,
                "as_of": "2026-12-11",
                "estimator": "latest",
                "track_days": 60,
            },
            dataset=real_ds,
        )
        assert tr["decision_days"] == 34
        assert tr["skipped"] == 2
        assert tr["stayed_home"] == 19
        assert tr["won"] == 6
        assert tr["not_ahead"] == 6
        assert tr["no_report"] == 1
        assert tr["skipped"] + tr["stayed_home"] + tr["won"] + tr["not_ahead"] + tr["no_report"] == 34
        assert tr["mean_gain_all_rs_per_qtl"] == pytest.approx(-3.39, abs=0.01)

        # Full-plan replay (§18.2)
        fp = tr["full_plan"]
        assert fp["decision_days"] == 34
        assert fp["non_skipped_days"] == 32
        assert fp["skipped"] == 2
        assert fp["stayed_home"] == 19
        assert fp["beat_home_strict"] == 5
        assert fp["no_report"] == 2
        assert fp["total_gain_rs"] == pytest.approx(-216918.0, abs=0.01)

    def test_estimator_comparison_table_and_holdout(self, real_ds: ca.MandiDataset) -> None:
        res = ca.check("compare_estimators", {}, dataset=real_ds)
        by_pair = {(r["origin"], r["variety_group"]): r for r in res["in_sample"]}

        r_lr = by_pair[("Lasalgaon", "Red")]
        assert r_lr["decision_days"] == 34
        assert r_lr["latest_mean_rs_per_qtl"] == pytest.approx(-3.39, abs=0.01)
        assert r_lr["median_mean_rs_per_qtl"] == pytest.approx(-44.54, abs=0.01)

        r_lu = by_pair[("Lasalgaon", "Unhali")]
        assert r_lu["decision_days"] == 140
        assert r_lu["latest_mean_rs_per_qtl"] == pytest.approx(78.61, abs=0.01)
        assert r_lu["median_mean_rs_per_qtl"] == pytest.approx(56.62, abs=0.01)
        assert r_lu["latest_median_regret_rs_per_qtl"] == pytest.approx(10.71, abs=0.02)
        assert r_lu["median_median_regret_rs_per_qtl"] == pytest.approx(33.69, abs=0.02)

        r_yr = by_pair[("Yeola", "Red")]
        assert r_yr["decision_days"] == 14
        assert r_yr["latest_mean_rs_per_qtl"] == pytest.approx(272.29, abs=0.01)
        assert r_yr["median_mean_rs_per_qtl"] == pytest.approx(257.56, abs=0.01)

        r_nu = by_pair[("Lasalgaon(Niphad)", "Unhali")]
        assert r_nu["decision_days"] == 144
        assert r_nu["latest_mean_rs_per_qtl"] == pytest.approx(175.70, abs=0.01)
        assert r_nu["median_mean_rs_per_qtl"] == pytest.approx(169.64, abs=0.01)

        # Hold-out split (Jun-Sep train vs Oct-Dec test)
        ho = {(r["origin"], r["variety_group"]): r for r in res["hold_out"]}
        assert ho[("Lasalgaon", "Unhali")]["train_decision_days"] == 91
        assert ho[("Lasalgaon", "Unhali")]["test_decision_days"] == 49
        assert ho[("Lasalgaon", "Unhali")]["train_chosen_by_rs5_rule"] == "median"
        assert ho[("Lasalgaon", "Unhali")]["test_winner"] == "latest"

    def test_check_trip_quote_vinchur_both_weeks_unit_trap_and_ties(self, real_ds: ca.MandiDataset) -> None:
        # Week 1: 5 to 11 Dec
        w1 = ca.check(
            "check_trip_quote",
            {
                "commodity": "Onion",
                "origin": "Vinchur",
                "destination": "Lasalgaon",
                "variety": "Red",
                "quantity_qtl": 20,
                "trip_cost_rs": 1400,
                "date_from": "2026-12-05",
                "date_to": "2026-12-11",
                "min_winning_days": 3,
                "require_break_even_total": True,
            },
            dataset=real_ds,
        )
        assert w1["answer_null"] is False
        assert w1["matched_dates"] == [
            "2026-12-05",
            "2026-12-07",
            "2026-12-08",
            "2026-12-09",
            "2026-12-10",
            "2026-12-11",
        ]
        assert w1["unmatched_dates"] == ["2026-12-06"]
        assert w1["rooms_rs"] == [0, 3000, 2000, 1000, -2000, 0]
        assert w1["wins"] == 2
        assert w1["ties"] == 0
        assert w1["losses"] == 4
        assert w1["max_quote_for_k_rs"] == 999
        assert w1["break_even_quote_rs"] == 666
        assert w1["effective_max_quote_rs"] == 666
        assert w1["lines"] == [
            25530, 25542, 25740, 25758, 25875, 25894,
            26019, 26034, 26148, 26163, 26274, 26287,
        ]

        # Tie rule at exact ₹1,000
        w1_tie = ca.check(
            "check_trip_quote",
            {
                "commodity": "Onion",
                "origin": "Vinchur",
                "destination": "Lasalgaon",
                "variety": "Red",
                "quantity_qtl": 20,
                "trip_cost_rs": 1000,
                "date_from": "2026-12-05",
                "date_to": "2026-12-11",
                "min_winning_days": 3,
            },
            dataset=real_ds,
        )
        assert w1_tie["wins"] == 2
        assert w1_tie["ties"] == 1
        assert w1_tie["losses"] == 3
        assert w1_tie["passes_min_days"] is False

        w1_allow_tie = ca.check(
            "check_trip_quote",
            {
                "commodity": "Onion",
                "origin": "Vinchur",
                "destination": "Lasalgaon",
                "variety": "Red",
                "quantity_qtl": 20,
                "trip_cost_rs": 1000,
                "date_from": "2026-12-05",
                "date_to": "2026-12-11",
                "min_winning_days": 3,
                "allow_ties": True,
            },
            dataset=real_ds,
        )
        assert w1_allow_tie["passes_min_days"] is True
        assert w1_allow_tie["max_quote_for_k_rs"] == 1000

        # Week 2: 28 Nov to 4 Dec
        w2 = ca.check(
            "check_trip_quote",
            {
                "commodity": "Onion",
                "origin": "Vinchur",
                "destination": "Lasalgaon",
                "variety": "Red",
                "quantity_qtl": 20,
                "trip_cost_rs": 1400,
                "date_from": "2026-11-28",
                "date_to": "2026-12-04",
                "min_winning_days": 3,
            },
            dataset=real_ds,
        )
        assert w2["matched_dates"] == [
            "2026-11-30",
            "2026-12-01",
            "2026-12-02",
            "2026-12-03",
            "2026-12-04",
        ]
        assert w2["rooms_rs"] == [10000, 4000, 1500, 1500, 20]
        assert w2["wins"] == 4
        assert w2["ties"] == 0
        assert w2["losses"] == 1
        assert w2["lines"] == [
            24825, 24849, 24971, 24990, 25117, 25134, 25265, 25284, 25405, 25422,
        ]

        # Unit trap: 1400/trip vs 70/q coincide at 20 q, diverge at 10 q
        u20_trip = ca.check(
            "check_trip_quote",
            {"commodity": "Onion", "origin": "Vinchur", "destination": "Lasalgaon", "variety": "Red",
             "quantity_qtl": 20, "trip_cost_rs": 1400, "date_from": "2026-12-05", "date_to": "2026-12-11"},
            dataset=real_ds,
        )
        u20_pq = ca.check(
            "check_trip_quote",
            {"commodity": "Onion", "origin": "Vinchur", "destination": "Lasalgaon", "variety": "Red",
             "quantity_qtl": 20, "trip_cost_rs_per_qtl": 70, "date_from": "2026-12-05", "date_to": "2026-12-11"},
            dataset=real_ds,
        )
        assert u20_trip["wins"] == u20_pq["wins"] == 2

        u10_trip = ca.check(
            "check_trip_quote",
            {"commodity": "Onion", "origin": "Vinchur", "destination": "Lasalgaon", "variety": "Red",
             "quantity_qtl": 10, "trip_cost_rs": 1400, "date_from": "2026-12-05", "date_to": "2026-12-11"},
            dataset=real_ds,
        )
        u10_pq = ca.check(
            "check_trip_quote",
            {"commodity": "Onion", "origin": "Vinchur", "destination": "Lasalgaon", "variety": "Red",
             "quantity_qtl": 10, "trip_cost_rs_per_qtl": 70, "date_from": "2026-12-05", "date_to": "2026-12-11"},
            dataset=real_ds,
        )
        assert u10_trip["quote_total_rs"] == 1400 and u10_trip["wins"] == 1
        assert u10_pq["quote_total_rs"] == 700 and u10_pq["wins"] == 2

    def test_origin_no_data_same_town_zero_km_and_non_geocoded(self, real_ds: ca.MandiDataset) -> None:
        # Lasalgaon has only Onion rows. Decision D8 (13 Dec, replacing the earlier answer_null): the plan uses
        # the away mandis only and never treats another mandi as home, so there is no home total and no gain.
        tom = ca.check(
            "plan_trucks",
            {"commodity": "Tomato", "origin": "Lasalgaon", "quantity_qtl": 70, "as_of": "2026-12-11"},
            dataset=real_ds,
        )
        assert tom["answer_null"] is False and tom["no_home_price"] is True
        assert tom["home_total_rs"] is None and tom["gain_rs"] is None and tom["track_record"] is None
        assert "Lasalgaon" not in {p["mandi"] for p in tom["plan"]}
        # the winning-days rule compares with home, so without a home price it still refuses, naming nearby mandis
        tom_k = ca.check(
            "plan_trucks",
            {"commodity": "Tomato", "origin": "Lasalgaon", "quantity_qtl": 70, "as_of": "2026-12-11",
             "min_winning_days": 2},
            dataset=real_ds,
        )
        assert tom_k["answer_null"] is True
        assert len(tom_k["nearby_with_prices"]) > 0

        # Non-geocoded origin (Kolhapur) fails plan_trucks, succeeds in check_trip_quote
        kol = ca.check(
            "plan_trucks",
            {"commodity": "Onion", "origin": "Kolhapur", "quantity_qtl": 70},
            dataset=real_ds,
        )
        assert kol["answer_null"] is True
        assert "no coordinates" in kol["reason"]

        # Same-town 0 km pair: Devala <-> Deola (Shri Rameshwar, private)
        # Excluded from plan_trucks
        plan_dev = ca.check(
            "plan_trucks",
            {"commodity": "Onion", "origin": "Devala", "variety": "Red", "quantity_qtl": 70,
             "as_of": "2026-12-11", "include_track_record": False},
            dataset=real_ds,
        )
        assert plan_dev["answer_null"] is False
        excl_map = {e["mandi"]: e["reason"] for e in plan_dev["excluded"]}
        assert "Deola (Shri Rameshwar, private)" in excl_map
        assert "same town" in excl_map["Deola (Shri Rameshwar, private)"]

        # Allowed in check_trip_quote
        ctq_same = ca.check(
            "check_trip_quote",
            {"commodity": "Onion", "origin": "Devala", "destination": "Deola (Shri Rameshwar, private)",
             "variety": "Red", "quantity_qtl": 20, "trip_cost_rs": 500,
             "date_from": "2026-12-01", "date_to": "2026-12-11"},
            dataset=real_ds,
        )
        assert ctq_same["answer_null"] is False
        assert ctq_same["n_matched"] > 0

    def test_name_resolution_aliases_and_case_collision(self, real_ds: ca.MandiDataset) -> None:
        assert real_ds.resolve_market("लासलगाव") == ("Lasalgaon", None)
        assert real_ds.resolve_market("सिन्नर") == ("Sinner", None)
        assert real_ds.resolve_market("APMC Lasalgaon") == ("Lasalgaon", None)
        assert real_ds.resolve_market("Lasalgan") == ("Lasalgaon", None)  # fuzzy >= 0.85
        assert real_ds.resolve_commodity("कांदा") == ("Onion", None)
        assert real_ds.resolve_variety("Onion", "लाल") == ("Red", None)
        # Case-sensitive exact disambiguates Chandrapur vs CHANDRAPUR; lowercase triggers ambiguity
        assert real_ds.resolve_market("Chandrapur") == ("Chandrapur", None)
        m, err = real_ds.resolve_market("chandrapur")
        assert m is None and err is not None and "did you mean" in err


# =============================================================================
# 2. Hand Fixtures from design-best.md §10 (In-Memory Tables)
# =============================================================================


def _build_rule_fixture_ds(
    mandis_subset: set[str] | None = None,
    b_fourth_day: bool = False,
) -> ca.MandiDataset:
    """Build exact in-memory fixture from design-best.md §10."""
    base = date(2026, 12, 1)  # days 1..7 are Dec 1..Dec 7
    km_map = {"H": 0, "A": 40, "B": 60, "C": 190, "D": 100, "E": 84, "F": 60}
    keep = mandis_subset if mandis_subset is not None else set(km_map.keys())

    price_rows = []

    def add(m: str, day_idx: int, modal: int, grade: str = "Local", lo: int | None = None, hi: int | None = None) -> None:
        if m not in keep:
            return
        d = (base + timedelta(days=day_idx - 1)).isoformat()
        price_rows.append(
            {
                "state": "Maharashtra",
                "district": "Nashik",
                "market": f"{m} APMC",
                "commodity": "Onion",
                "variety": "Red",
                "grade": grade,
                "arrival_date": d,
                "min_price": lo if lo is not None else modal - 100,
                "max_price": hi if hi is not None else modal + 100,
                "modal_price": modal,
            }
        )

    # H: 1900 every day (days 1..7)
    for d in range(1, 8):
        add("H", d, 1900)
    # A: 2000 on 6 days, plus day 4 as two grade rows 1950 and 2050 -> median 2000
    for d in [1, 2, 3, 5, 6, 7]:
        add("A", d, 2000)
    add("A", 4, 1950, grade="Local")
    add("A", 4, 2050, grade="FAQ")
    # B: 2300 on only 3 days (4 if b_fourth_day)
    for d in ([1, 2, 3, 4] if b_fourth_day else [1, 2, 3]):
        add("B", d, 2300)
    # C: 2600 on 7 days (190 km > 150)
    for d in range(1, 8):
        add("C", d, 2600)
    # D: 1975 on days 1..6, 20000 on day 7 (typo -> flagged implausible against 6-day trailing median 1975)
    for d in range(1, 7):
        add("D", d, 1975)
    add("D", 7, 20000, lo=15000, hi=25000)
    # E: 2025 on 7 days
    for d in range(1, 8):
        add("E", d, 2025)
    # F: 2000 on 5 days
    for d in [1, 2, 3, 4, 5]:
        add("F", d, 2000)

    markets_rows = [
        {"mandi": m, "market": f"{m} APMC", "district": "Nashik", "town": m, "lat": 20.0, "lon": 74.0, "coord_source": "fixture"}
        for m in sorted(keep)
    ]
    dist_rows = []
    for fm in sorted(keep):
        for tm in sorted(keep):
            dist_rows.append(
                {
                    "from_mandi": fm,
                    "to_mandi": tm,
                    "road_km": 0 if fm == tm else (km_map[tm] if fm == "H" else abs(km_map[fm] - km_map[tm]) + 10),
                    "source": "fixture",
                }
            )
    return ca.MandiDataset.from_frames(
        pd.DataFrame(price_rows),
        pd.DataFrame(markets_rows),
        pd.DataFrame(dist_rows),
    )


def _build_track_record_fixture_ds(drop_y_d5: bool = False) -> ca.MandiDataset:
    """Build exact in-memory track record fixture from design-best.md §10."""
    base = date(2026, 12, 1)  # d1..d6 = Dec 1..Dec 6
    table = {
        1: {"H": 1000, "X": 1100, "Y": 1000},
        2: {"H": 1000, "X": 1100, "Y": 1000},
        3: {"H": 1000, "X": 1100, "Y": 1000},
        4: {"H": 1000, "X": 1000, "Y": 1200},
        5: {"H": 1000, "X": 1000, "Y": 1200},
        6: {"H": 1000, "X": 1000, "Y": 1200},
    }
    price_rows = []
    for day_idx, vals in table.items():
        d = (base + timedelta(days=day_idx - 1)).isoformat()
        for m, modal in vals.items():
            if drop_y_d5 and day_idx == 5 and m == "Y":
                continue
            price_rows.append(
                {
                    "state": "Maharashtra",
                    "district": "Nashik",
                    "market": f"{m} APMC",
                    "commodity": "Onion",
                    "variety": "Red",
                    "grade": "Local",
                    "arrival_date": d,
                    "min_price": modal - 50,
                    "max_price": modal + 50,
                    "modal_price": modal,
                }
            )
    markets_df = pd.DataFrame(
        [{"mandi": m, "market": f"{m} APMC", "district": "Nashik", "town": m, "lat": 20.0, "lon": 74.0, "coord_source": "fixture"} for m in ["H", "X", "Y"]]
    )
    km = {"H": 0, "X": 20, "Y": 50}
    dist_df = pd.DataFrame(
        [
            {"from_mandi": a, "to_mandi": b, "road_km": 0 if a == b else (km[b] if a == "H" else 30), "source": "fixture"}
            for a in ["H", "X", "Y"]
            for b in ["H", "X", "Y"]
        ]
    )
    return ca.MandiDataset.from_frames(pd.DataFrame(price_rows), markets_df, dist_df)


class TestHandFixtures:
    def test_rule_fixture_core_and_all_variants(self) -> None:
        ds = _build_rule_fixture_ds()
        # D's day 7 typo row must be flagged implausible
        assert len(ds.flagged_rows) == 1
        assert ds.flagged_rows.iloc[0]["mandi"] == "D"
        assert ds.flagged_rows.iloc[0]["flag"] == "implausible"

        base_args = {
            "commodity": "Onion",
            "variety": "Red",
            "origin": "H",
            "quantity_qtl": 230,
            "truck_capacity_qtl": 100,
            "truck_cost_rs_per_km": 80,
            "max_km": 150,
            "max_trucks_per_mandi": 1,
            "commission_pct": 4,
            "commission_paid_by_seller": True,
            "handling_rs_per_qtl": 7,
            "days": 7,
            "min_reporting_days": 4,
            "estimator": "median",
            "close_call_rs_per_qtl": 10,
            "as_of": "2026-12-07",
            "include_track_record": False,
        }
        res = ca.check("plan_trucks", base_args, dataset=ds)
        assert res["answer_null"] is False
        assert res["plan"] == [
            {"mandi": "A", "qtl": 100},
            {"mandi": "E", "qtl": 100},
            {"mandi": "H", "qtl": 30},
        ]
        assert res["plan_total_rs"] == 429590
        assert res["home_total_rs"] == 417910
        assert res["gain_rs"] == 11680
        assert res["cap_cost_rs"] == 1120  # 430710 - 429590

        # Exclusions: B (3 of 7) and C (190 km > 150)
        excl_mandis = {e["mandi"] for e in res["excluded"]}
        assert excl_mandis == {"B", "C"}

        # Distance to next best & close call
        d2nb = {x["mandi"]: x for x in res["distance_to_next_best"]}
        assert d2nb["A"]["alt_total_rs"] == 427990
        assert d2nb["A"]["gap_rs_per_qtl"] == pytest.approx(16.0)
        assert d2nb["A"]["close_call"] is False
        assert d2nb["E"]["alt_total_rs"] == 429110
        assert d2nb["E"]["gap_rs_per_qtl"] == pytest.approx(4.8)
        assert d2nb["E"]["close_call"] is True
        assert d2nb["H"]["alt_total_rs"] == 427670
        assert d2nb["H"]["gap_rs_per_qtl"] == pytest.approx(64.0)
        assert d2nb["H"]["close_call"] is False

        # Variant 1: Commission toggle off (buyer pays) -> total 447,970
        res_no_comm = ca.check("plan_trucks", {**base_args, "commission_paid_by_seller": False}, dataset=ds)
        assert res_no_comm["plan"] == res["plan"]
        assert res_no_comm["plan_total_rs"] == 447970

        # Variant 2: Distance limit max_km=70 -> removes D and E -> plan A, F, H = 429,110
        res_70 = ca.check("plan_trucks", {**base_args, "max_km": 70}, dataset=ds)
        assert res_70["plan"] == [
            {"mandi": "A", "qtl": 100},
            {"mandi": "F", "qtl": 100},
            {"mandi": "H", "qtl": 30},
        ]
        assert res_70["plan_total_rs"] == 429110

        # Variant 3: Home is never capped (H, A, D only) -> 100 A, 100 H, 30 H = 424,310
        ds_had = _build_rule_fixture_ds(mandis_subset={"H", "A", "D"})
        res_had = ca.check("plan_trucks", base_args, dataset=ds_had)
        assert res_had["plan"] == [
            {"mandi": "A", "qtl": 100},
            {"mandi": "H", "qtl": 100},
            {"mandi": "H", "qtl": 30},
        ]
        assert res_had["plan_total_rs"] == 424310

        # Variant 4: Interview swap — give B a 4th reporting day at 2300 -> 100 B, 100 A, 30 H = 457,910
        ds_b4 = _build_rule_fixture_ds(b_fourth_day=True)
        res_b4 = ca.check("plan_trucks", base_args, dataset=ds_b4)
        assert res_b4["plan"] == [
            {"mandi": "B", "qtl": 100},
            {"mandi": "A", "qtl": 100},
            {"mandi": "H", "qtl": 30},
        ]
        assert res_b4["plan_total_rs"] == 457910

    def test_track_record_fixture_median_latest_and_no_report(self) -> None:
        ds = _build_track_record_fixture_ds(drop_y_d5=False)
        common = {
            "commodity": "Onion",
            "variety": "Red",
            "origin": "H",
            "quantity_qtl": 100,
            "truck_capacity_qtl": 100,
            "truck_cost_rs_per_km": 100,
            "max_km": 150,
            "commission_pct": 0,
            "commission_paid_by_seller": False,
            "handling_rs_per_qtl": 0,
            "days": 3,
            "min_reporting_days": 2,
            "close_call_rs_per_qtl": 10,
            "start_date": "2026-12-03",
            "as_of": "2026-12-06",
            "include_full_plan": False,
        }
        med = ca.check("track_record", {**common, "estimator": "median"}, dataset=ds)
        assert [d["pick"] for d in med["details"]] == ["X", "X", "X", "Y"]
        assert (med["won"], med["not_ahead"], med["stayed_home"], med["no_report"]) == (2, 2, 0, 0)
        assert med["median_regret_all_rs_per_qtl"] == pytest.approx(85.0)

        lat = ca.check("track_record", {**common, "estimator": "latest"}, dataset=ds)
        assert [d["pick"] for d in lat["details"]] == ["X", "X", "Y", "Y"]
        assert (lat["won"], lat["not_ahead"], lat["stayed_home"], lat["no_report"]) == (3, 1, 0, 0)
        assert lat["median_regret_all_rs_per_qtl"] == pytest.approx(0.0)

        # Separate case: remove Y's d5 row -> d5 is a no-report miss
        ds_miss = _build_track_record_fixture_ds(drop_y_d5=True)
        lat_miss = ca.check("track_record", {**common, "estimator": "latest"}, dataset=ds_miss)
        assert (lat_miss["won"], lat_miss["not_ahead"], lat_miss["stayed_home"], lat_miss["no_report"]) == (2, 1, 0, 1)
        d5_rec = [d for d in lat_miss["details"] if d["date"] == "2026-12-05"][0]
        assert d5_rec["status"] == "no_report" and d5_rec["pick"] == "Y"

    def test_greedy_trap_exact_beats_full_load_first_greedy(self) -> None:
        """Classic greedy trap: putting full load on A blocks A from taking the profitable
        remainder load, whereas sending full load to B and remainder to A yields strictly more.
        """
        # Origin H: net 100, km 0 -> full(100)=10000, rem(20)=2000
        # Mandi A: net 120, km 1 (cost 80) -> full(100)=11920, rem(20)=2320
        # Mandi B: net 158, km 50 (cost 4000) -> full(100)=11800, rem(20)=-840
        # Greedy (full load first): 100->A (11920), 20->H (2000) => 13920.
        # Exact optimal (cap=1): 100->B (11800), 20->A (2320) => 14120 (+200 over greedy!).
        # Unconstrained: 100->A + 20->A => 14240.
        cand_info = {
            "H": {"km_eff": Decimal(0), "full_value": Decimal(10000), "rem_value": Decimal(2000)},
            "A": {"km_eff": Decimal(1), "full_value": Decimal(11920), "rem_value": Decimal(2320)},
            "B": {"km_eff": Decimal(50), "full_value": Decimal(11800), "rem_value": Decimal(-840)},
        }
        best_bb, ru_bb, _ = ca.solve_plan_bruteforce(
            cand_info, "H", 1, Decimal(100), Decimal(20), 1, {"H", "A", "B"}, {"H", "A", "B"}, find_runner_up=True
        )
        best_un, _ = ca.solve_plan_unpruned(
            cand_info, "H", 1, Decimal(100), Decimal(20), 1, {"H", "A", "B"}, {"H", "A", "B"}
        )
        assert best_bb is not None and best_un is not None
        assert best_bb["total_val"] == Decimal(14120)
        assert best_un["total_val"] == Decimal(14120)
        assert sorted(best_bb["assignment"]) == [("A", Decimal(20)), ("B", Decimal(100))]
        assert ru_bb is not None and ru_bb["total_val"] == Decimal(13920)


# =============================================================================
# 3. Brute-Force Cross-Verification (Branch-and-Bound vs Unpruned Exhaustive)
# =============================================================================


def test_branch_and_bound_matches_unpruned_bruteforce_300_cases() -> None:
    rng = random.Random(43501)
    for case_i in range(300):
        n_mandis = rng.randint(2, 6)
        mandis = ["H"] + [f"M{k}" for k in range(1, n_mandis)]
        n_full = rng.randint(0, 4)
        has_rem = rng.choice([True, False]) if n_full > 0 else True
        full_q = Decimal(rng.choice([50, 70, 100]))
        rem_q = Decimal(rng.randint(5, int(full_q) - 5)) if has_rem else None
        cap_lim = rng.choice([None, 1, 2])
        # Deliberately induce ties ~30% of the time
        use_small_grid = rng.random() < 0.35

        cand_info = {}
        for m in mandis:
            km = Decimal(0) if m == "H" else Decimal(rng.choice([5, 10, 20, 40]) if use_small_grid else rng.randint(1, 140))
            net = Decimal(rng.choice([1000, 1020, 1040]) if use_small_grid else rng.randint(800, 2500))
            cost = Decimal(80) * km
            cand_info[m] = {
                "km_eff": km,
                "full_value": full_q * net - cost,
                "rem_value": (rem_q * net - cost) if rem_q is not None else None,
            }

        # Random eligibility masks (origin always eligible)
        elig_full = {"H"} | {m for m in mandis[1:] if rng.random() < 0.85}
        elig_rem = {"H"} | {m for m in mandis[1:] if rng.random() < 0.7}

        best_bb, ru_bb, _ = ca.solve_plan_bruteforce(
            cand_info, "H", n_full, full_q, rem_q, cap_lim, elig_full, elig_rem, find_runner_up=True
        )
        best_un, _ = ca.solve_plan_unpruned(
            cand_info, "H", n_full, full_q, rem_q, cap_lim, elig_full, elig_rem
        )
        assert best_bb is not None and best_un is not None
        assert best_bb["total_val"] == best_un["total_val"], f"case {case_i} value mismatch"
        assert best_bb["total_km"] == best_un["total_km"], f"case {case_i} km tie-break mismatch"
        assert sorted(best_bb["assignment"]) == sorted(best_un["assignment"]), f"case {case_i} assign tie-break mismatch"

        # Also cross-check runner-up against brute-force enumeration of all distinct canonical plans
        if ru_bb is not None:
            assert ca._plan_key(best_bb["total_val"], best_bb["total_km"], best_bb["assignment"]) < ca._plan_key(
                ru_bb["total_val"], ru_bb["total_km"], ru_bb["assignment"]
            )


# =============================================================================
# 4. Required Property Tests
# =============================================================================


class TestProperties:
    def test_property_1_raising_truck_cost_never_adds_away_load(self, real_ds: ca.MandiDataset) -> None:
        rng = random.Random(1001)
        origins = ["Lasalgaon", "Yeola", "Sinner", "Chandwad", "Manmad", "Pimpalgaon Baswant", "Kopargaon"]
        dates = ["2026-07-15", "2026-08-20", "2026-09-25", "2026-10-30", "2026-11-25", "2026-12-11"]
        checked = 0
        for _ in range(80):
            orig = rng.choice(origins)
            as_of = rng.choice(dates)
            qty = rng.randint(20, 350)
            cap = rng.choice([40, 70, 100])
            lim = rng.choice([None, 1, 2])
            est = rng.choice(["latest", "median"])
            c1 = rng.choice([0, 20, 50, 80, 120])
            c2 = c1 + rng.choice([10, 30, 60, 100])
            base = dict(
                commodity="Onion", origin=orig, quantity_qtl=qty, truck_capacity_qtl=cap,
                max_trucks_per_mandi=lim, as_of=as_of, estimator=est, include_track_record=False,
            )
            r1 = ca.check("plan_trucks", {**base, "truck_cost_rs_per_km": c1}, dataset=real_ds)
            if r1["answer_null"]:
                continue
            r2 = ca.check("plan_trucks", {**base, "truck_cost_rs_per_km": c2}, dataset=real_ds)
            assert r2["answer_null"] is False
            away1 = sum(1 for x in r1["plan"] if x["mandi"] != orig)
            away2 = sum(1 for x in r2["plan"] if x["mandi"] != orig)
            assert away2 <= away1, f"Raised cost {c1}->{c2} added away load: {away1}->{away2} ({orig}, {as_of})"
            assert r2["total_km"] <= r1["total_km"] + 1e-9
            checked += 1
        assert checked >= 40

    def test_property_2_raising_mandi_price_never_takes_load_away(self) -> None:
        rng = random.Random(2002)
        for _ in range(100):
            mandis = ["H", "A", "B", "C", "D"]
            n_full = rng.randint(1, 4)
            rem_q = Decimal(rng.choice([0, 20, 35]))
            rem_arg = rem_q if rem_q > 0 else None
            full_q = Decimal(70)
            cap_lim = rng.choice([None, 1, 2])
            km_map = {"H": Decimal(0), **{m: Decimal(rng.randint(5, 120)) for m in mandis[1:]}}
            net_map = {m: Decimal(rng.randint(1500, 2600)) for m in mandis}

            def build_ci(nm: dict[str, Decimal]) -> dict[str, dict]:
                return {
                    m: {
                        "km_eff": km_map[m],
                        "full_value": full_q * nm[m] - Decimal(80) * km_map[m],
                        "rem_value": (rem_arg * nm[m] - Decimal(80) * km_map[m]) if rem_arg is not None else None,
                    }
                    for m in mandis
                }

            all_m = set(mandis)
            p1, _, _ = ca.solve_plan_bruteforce(build_ci(net_map), "H", n_full, full_q, rem_arg, cap_lim, all_m, all_m)
            assert p1 is not None
            target = rng.choice(mandis)
            nm2 = dict(net_map)
            nm2[target] = nm2[target] + Decimal(rng.choice([1, 25, 150, 500]))
            p2, _, _ = ca.solve_plan_bruteforce(build_ci(nm2), "H", n_full, full_q, rem_arg, cap_lim, all_m, all_m)
            assert p2 is not None
            cnt1 = sum(1 for m, _ in p1["assignment"] if m == target)
            cnt2 = sum(1 for m, _ in p2["assignment"] if m == target)
            q1 = sum((q for m, q in p1["assignment"] if m == target), Decimal(0))
            q2 = sum((q for m, q in p2["assignment"] if m == target), Decimal(0))
            assert cnt2 >= cnt1, f"Raising {target} price reduced loads {cnt1} -> {cnt2}"
            assert q2 >= q1, f"Raising {target} price reduced qtl {q1} -> {q2}"

    def test_property_3_and_4_removing_cap_and_plan_vs_home(self, real_ds: ca.MandiDataset) -> None:
        rng = random.Random(3003)
        origins = ["Lasalgaon", "Yeola", "Sinner", "Pimpalgaon Baswant", "Nashik", "Pune", "Dhule"]
        dates = ["2026-06-20", "2026-08-15", "2026-10-15", "2026-11-28", "2026-12-11"]
        checked = 0
        for _ in range(80):
            orig = rng.choice(origins)
            comm = rng.choice(["Onion", "Tomato", "Potato"])
            qty = rng.randint(15, 450)
            cap = rng.choice([30, 70, 100])
            lim = rng.choice([1, 2, 3])
            as_of = rng.choice(dates)
            args = dict(
                commodity=comm, origin=orig, quantity_qtl=qty, truck_capacity_qtl=cap,
                max_trucks_per_mandi=lim, as_of=as_of, estimator=rng.choice(["latest", "median"]),
                include_track_record=False,
            )
            r_cap = ca.check("plan_trucks", args, dataset=real_ds)
            if r_cap["answer_null"]:
                continue
            r_uncap = ca.check("plan_trucks", {**args, "max_trucks_per_mandi": None}, dataset=real_ds)
            assert r_uncap["plan_total_rs"] >= r_cap["plan_total_rs"] - 1e-9
            if r_cap.get("no_home_price"):          # D8: no home price, so there is no plan-vs-home property
                assert r_cap["home_total_rs"] is None and r_uncap["home_total_rs"] is None
            else:
                assert r_cap["plan_total_rs"] >= r_cap["home_total_rs"] - 1e-9
                assert r_uncap["plan_total_rs"] >= r_uncap["home_total_rs"] - 1e-9
            assert r_cap["cap_cost_rs"] == pytest.approx(r_uncap["plan_total_rs"] - r_cap["plan_total_rs"], abs=1e-6)
            checked += 1
        assert checked >= 30

    def test_property_5_quote_boundary_ceil_room_k(self, real_ds: ca.MandiDataset) -> None:
        rng = random.Random(5005)
        pairs = [
            ("Vinchur", "Lasalgaon", "Onion", "Red"),
            ("Lasalgaon", "Nashik", "Onion", "Red"),
            ("Lasalgaon", "Sinner", "Onion", "Red"),
            ("Lasalgaon(Niphad)", "Lasalgaon", "Onion", "Unhali"),
            ("Yeola", "Pimpalgaon Baswant", "Onion", "Unhali"),
            ("Nashik", "Pune", "Tomato", "Other"),
        ]
        checked = 0
        for _ in range(160):                      # about 3 in 10 draws are checkable on this data; keep the floor
            orig, dest, comm, var = rng.choice(pairs)
            end_d = date(2026, 6, 15) + timedelta(days=rng.randint(0, 179))
            span = rng.randint(5, 25)
            start_d = end_d - timedelta(days=span)
            qty = rng.choice([10, 15, 20, 33, 70])
            comm_seller = rng.choice([False, True])

            probe = ca.check(
                "check_trip_quote",
                {
                    "commodity": comm, "origin": orig, "destination": dest, "variety": var,
                    "quantity_qtl": qty, "date_from": start_d.isoformat(), "date_to": end_d.isoformat(),
                    "commission_paid_by_seller": comm_seller,
                },
                dataset=real_ds,
            )
            if probe["answer_null"] or probe["n_matched"] == 0:
                continue
            n = probe["n_matched"]
            k = rng.randint(1, n)
            rooms_sorted = sorted(probe["rooms_rs"], reverse=True)
            room_k = rooms_sorted[k - 1]
            if room_k <= 0:
                res_k = ca.check(
                    "check_trip_quote",
                    {
                        "commodity": comm, "origin": orig, "destination": dest, "variety": var,
                        "quantity_qtl": qty, "date_from": start_d.isoformat(), "date_to": end_d.isoformat(),
                        "commission_paid_by_seller": comm_seller, "min_winning_days": k,
                    },
                    dataset=real_ds,
                )
                assert res_k["max_quote_for_k_rs"] is None
                continue

            q_pass = math.ceil(room_k) - 1
            q_fail = math.ceil(room_k)
            r_pass = ca.check(
                "check_trip_quote",
                {
                    "commodity": comm, "origin": orig, "destination": dest, "variety": var,
                    "quantity_qtl": qty, "trip_cost_rs": q_pass,
                    "date_from": start_d.isoformat(), "date_to": end_d.isoformat(),
                    "commission_paid_by_seller": comm_seller, "min_winning_days": k,
                },
                dataset=real_ds,
            )
            r_fail = ca.check(
                "check_trip_quote",
                {
                    "commodity": comm, "origin": orig, "destination": dest, "variety": var,
                    "quantity_qtl": qty, "trip_cost_rs": q_fail,
                    "date_from": start_d.isoformat(), "date_to": end_d.isoformat(),
                    "commission_paid_by_seller": comm_seller, "min_winning_days": k,
                },
                dataset=real_ds,
            )
            assert r_pass["max_quote_for_k_rs"] == q_pass
            assert r_pass["wins"] >= k, f"ceil(room_k)-1={q_pass} gave {r_pass['wins']} < {k}"
            assert r_fail["wins"] < k, f"ceil(room_k)={q_fail} gave {r_fail['wins']} >= {k}"
            checked += 1
        assert checked >= 25


# =============================================================================
# 5. Independent SPEC §8 + §18.3 Number & Entity Check (32 Adversarial Tests)
# =============================================================================


SAMPLE_FACTS = {
    "A1": {"value": 2300, "unit": "rs_per_qtl", "label": "Nashik latest price", "entity": "Nashik", "lines": [26278]},
    "A2": {"value": 2306, "unit": "rs_per_qtl", "label": "Lasalgaon ref price", "entity": "Lasalgaon", "lines": [26148]},
    "A3": {"value": 188100, "unit": "rs", "label": "Full load value", "entity": "plan", "lines": [10432]},
    "A4": {"value": 12500000, "unit": "rs", "label": "Annual turnover", "entity": "plan", "lines": []},
    "A5": {"value": 150000, "unit": "rs", "label": "Load value", "entity": "plan", "lines": []},
    "A6": {"value": 350964, "unit": "rs", "label": "Plan total", "entity": "plan", "lines": [25530]},
    "A7": {"value": 15000000, "unit": "rs", "label": "Season revenue", "entity": "plan", "lines": []},
    "A8": {"value": -2000, "unit": "rs", "label": "Room on 10 Dec", "entity": "plan", "lines": [26148, 26163]},
    "A9": {"value": 16084, "unit": "rs", "label": "Gain over home", "entity": "plan", "lines": [26274]},
    "A10": {"value": 48.4, "unit": "km", "label": "Distance to Sinner", "entity": "Sinner", "lines": []},
    "A11": {"value": 3, "unit": "days", "label": "Sinner matched wins", "entity": "Sinner", "lines": []},
    "A12": {"value": 5, "unit": "days", "label": "Sinner matched days", "entity": "Sinner", "lines": []},
    "A13": {"value": 70, "unit": "qtl", "label": "Truck load", "entity": "Nashik", "lines": []},
}


ADVERSARIAL_CASES = [
    # 1. Exact cited value verifies
    ("exact_rs_per_qtl", "Lasalgaon fetched ₹2,306/qtl [A2].", "", True, {"verified": 1}),
    # 2. Close mismatch WITHOUT 'about' (0.26% off) MUST fail (SPEC §10 test_facts)
    ("close_mismatch_no_about", "Lasalgaon fetched ₹2,300 [A2].", "", False, {"mismatch": 1}),
    # 3. 'about' within 1% passes
    ("about_within_1pct", "Lasalgaon fetched about ₹2,300 [A2].", "", True, {"verified": 1}),
    # 4. 'about' outside 1% (4.6% off) fails
    ("about_outside_1pct", "Lasalgaon fetched about ₹2,200 [A2].", "", False, {"mismatch": 1}),
    # 5. Devanagari digits + 'लगभग' within 1% passes
    ("devanagari_lagbhag_1pct", "लासलगाव का भाव लगभग ₹२,३०० [A2] रहा।", "", True, {"verified": 1}),
    # 6. Bare [A2] renders formatted value
    ("bare_citation_render", "Lasalgaon modal price was [A2].", "", True, {"bare_rendered": 1}),
    # 7. Unknown fact id -> [?]
    ("unknown_fact_id", "The estimate is ₹2,300 [Z9].", "", False, {"unknown_id": 1}),
    # 8. Indian lakh comma grouping 1,88,100
    ("indian_lakh_grouping", "The truck brings ₹1,88,100 [A3].", "", True, {"verified": 1}),
    # 9. Indian crore comma grouping 1,25,00,000
    ("indian_crore_grouping", "Total value is ₹1,25,00,000 [A4].", "", True, {"verified": 1}),
    # 10. English '1.5 lakh' word multiplier
    ("word_1_5_lakh", "The load pays ₹1.5 lakh [A5].", "", True, {"verified": 1}),
    # 11. Devanagari 'लगभग ₹३.५१ लाख' matches 350964 (0.01% error)
    ("devanagari_lakh_approx", "कुल कमाई लगभग ₹३.५१ लाख [A6] होगी।", "", True, {"verified": 1}),
    # 12. English '1.5 crore' word multiplier
    ("word_1_5_crore", "Season value is ₹1.5 crore [A7].", "", True, {"verified": 1}),
    # 13. Devanagari Indian grouping exact ₹३,५०,९६४
    ("devanagari_indian_exact", "योजना की कुल कीमत ₹३,५०,९६४ [A6] है।", "", True, {"verified": 1}),
    # 14. Unicode minus negative exact match −₹2,000
    ("negative_unicode_minus", "Room on 10 Dec was −₹2,000 [A8].", "", True, {"verified": 1}),
    # 15. Sign-flip attack (+₹2,000 vs -2000) MUST fail
    ("sign_flip_attack", "Room on 10 Dec was ₹2,000 [A8].", "", False, {"mismatch": 1}),
    # 16. User's own question numbers (160, 70, 150) ignored
    ("user_question_numbers_ignored", "For 160 qtl using 70 qtl trucks within 150 km, plan total is ₹3,50,964 [A6].",
     "We have 160 qtl, 70 qtl trucks, within 150 km.", True, {"verified": 1, "user_number": 3}),
    # 17. Dates in English, ISO, range, and Devanagari ignored
    ("dates_ignored_multilingual", "From 5 to 11 Dec 2026 (2026-12-10, 10 दिसंबर 2026), total gain is ₹16,084 [A9].",
     "", True, {"verified": 1, "not_from_data": 0}),
    # 18. Invented stray number flagged not_from_data
    ("stray_invented_number", "Nashik paid ₹2,300/qtl [A1], beating yesterday by ₹999.", "", False, {"not_from_data": 1}),
    # 19. Uncited number equal to a fact value is 'uncited_match' (neutral, NOT verified!)
    ("uncited_fact_match_neutral", "Plan gain is ₹16,084 overall.", "", True, {"uncited_match": 1, "verified": 0}),
    # 20. Line number smuggling MUST FAIL (26148 is in fact['lines'], NOT fact['value']!)
    ("line_number_smuggling", "The price was ₹26,148 at Lasalgaon.", "", False, {"not_from_data": 1}),
    # 21. Entity swap in English: citing Nashik's [A1] in a Sinner clause -> entity_mismatch
    ("entity_swap_english", "Send the truck to Sinner at ₹2,300/qtl [A1].", "", False, {"entity_mismatch": 1}),
    # 22. Entity swap in Devanagari: citing Nashik's [A1] in a सिन्नर clause -> entity_mismatch
    ("entity_swap_devanagari", "सिन्नर को ₹२,३०० [A1] पर ट्रक भेजें।", "", False, {"entity_mismatch": 1}),
    # 23. Entity swap with Marathi agglutinative suffix 'सिन्नरला' -> entity_mismatch
    ("entity_swap_marathi_suffix", "सिन्नरला ₹२,३०० [A1] दराने पाठवा.", "", False, {"entity_mismatch": 1}),
    # 24. Valid Devanagari entity with Marathi suffix 'नाशिकमध्ये' -> verified
    ("entity_valid_marathi_suffix", "नाशिकमध्ये दर ₹२,३०० [A1] होता.", "", True, {"verified": 1}),
    # 25. entity='plan' allows naming any mandis in clause
    ("entity_plan_exempt", "Sending to Nashik and Sinner gains ₹16,084 [A9].", "", True, {"verified": 1}),
    # 26. Distance barrier (> 40 chars before [A2]) -> [A2] becomes bare, ₹2,300 is stray
    ("distance_over_40_chars",
     "Price was ₹9,876 after an extraordinarily long explanatory phrase with lots of filler text [A2].",
     "", False, {"bare_rendered": 1, "not_from_data": 1}),
    # 27. Cross-clause barrier: previous sentence's number does NOT bind to next sentence's bare [A1]
    ("cross_clause_barrier", "Lasalgaon had ₹2,306 [A2]. Nashik paid [A1].", "", True, {"verified": 1, "bare_rendered": 1}),
    # 28. Double citation attack: valid value + bogus unknown id
    ("double_citation_attack", "Nashik paid ₹2,300 [A1] [A99].", "", False, {"verified": 1, "unknown_id": 1}),
    # 29. Multiple numbers in same clause with user number + cited fact
    ("multi_number_same_clause", "Send 70 qtl [A13] to Nashik at ₹2,300/qtl [A1].", "", True, {"verified": 2}),
    # 30. Devanagari decimal '४८.४ किमी [A10]' for Sinner
    ("devanagari_decimal_km", "सिन्नर की दूरी ४८.४ किमी [A10] है।", "", True, {"verified": 1}),
    # 31. Decimal-point vs comma trap: ₹16.084 vs 16084 MUST fail!
    ("decimal_vs_comma_trap", "The gain is ₹16.084 [A9].", "", False, {"mismatch": 1}),
    # 32. Ratio / two counts in same clause: 3 of 5 days for Sinner
    ("ratio_counts_sinner", "Sinner won on 3 [A11] of 5 [A12] matched days.", "", True, {"verified": 2}),
]


@pytest.mark.parametrize("name,reply,question,expected_ok,expected_counts", ADVERSARIAL_CASES)
def test_adversarial_number_check(
    name: str,
    reply: str,
    question: str,
    expected_ok: bool,
    expected_counts: dict[str, int],
    real_aliases: dict[str, set[str]],
) -> None:
    res = nc.verify_reply(reply, SAMPLE_FACTS, user_question=question, mandi_aliases=real_aliases)
    assert res["ok"] is expected_ok, f"{name}: expected ok={expected_ok}, got {res}"
    for k, v in expected_counts.items():
        assert res["counts"][k] == v, f"{name}: count[{k}] expected {v}, got {res['counts'][k]} ({res})"
    if name == "bare_citation_render":
        assert "₹2,306/qtl" in res["rendered_text"]
    if name == "unknown_fact_id":
        assert "[?]" in res["rendered_text"]


# =============================================================================
# 6. CLI Smoke Test
# =============================================================================


def test_cli_json_interface() -> None:
    payload = json.dumps({"commodity": "Onion", "market": "Lasalgaon", "date": "2026-12-10", "variety": "Red"})
    proc = subprocess.run(
        [sys.executable, "-I", str(CHECKER_DIR / "check_answer.py"), "get_prices", "--json", payload],
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=True,
    )
    out = json.loads(proc.stdout)
    assert out["answer_null"] is False
    assert out["rows"][0]["line"] == 26148
    assert out["rows"][0]["modal_price"] == 2300
