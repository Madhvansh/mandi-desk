"""design-best §10 track record fixture, plus the real-data accounting from SPEC §6."""
import datetime as dt
import pytest
from conftest import make_store
from mandi_desk.rule import plan_trucks

D = [dt.date(2026, 12, 1) + dt.timedelta(days=i) for i in range(6)]
X = [1100, 1100, 1100, 1000, 1000, 1000]
Y = [1000, 1000, 1000, 1200, 1200, 1200]

def prices(drop_y_d5=False):
    p = [("H", d, 1000) for d in D] + [("X", d, x) for d, x in zip(D, X)]
    p += [("Y", d, y) for i, (d, y) in enumerate(zip(D, Y)) if not (drop_y_d5 and i == 4)]
    return p

ARGS = dict(commodity="Onion", origin="H", quantity_qtl=100, variety="Red", truck_capacity_qtl=100,
            truck_cost_rs_per_km=100, commission_pct=0, handling_rs_per_qtl=0, days=3, min_reporting_days=2,
            track_days=4, as_of=D[5].isoformat(), close_call_rs_per_qtl=10, max_km=150)

@pytest.fixture(scope="module")
def fx(tmp_path_factory):
    return make_store(tmp_path_factory.mktemp("tr"), prices(), {("H", "X"): 20, ("H", "Y"): 50})

def outcomes(tr):
    return [(d["pick"], d["outcome"]) for d in tr["days"]]

def test_median_lags(fx):
    tr = plan_trucks(fx, {**ARGS, "estimator": "median"})["answer"]["track_record"]
    assert outcomes(tr) == [("X", "won"), ("X", "not ahead"), ("X", "not ahead"), ("Y", "won")]
    assert (tr["won"], tr["not_ahead"], tr["stayed_home"], tr["no_report"]) == (2, 2, 0, 0)
    assert tr["median_regret"] == 85

def test_latest_follows(fx):
    tr = plan_trucks(fx, {**ARGS, "estimator": "latest"})["answer"]["track_record"]
    assert outcomes(tr) == [("X", "won"), ("X", "not ahead"), ("Y", "won"), ("Y", "won")]
    assert tr["median_regret"] == 0

def test_no_report_is_a_miss(tmp_path):
    s = make_store(tmp_path, prices(drop_y_d5=True), {("H", "X"): 20, ("H", "Y"): 50})
    tr = plan_trucks(s, {**ARGS, "estimator": "latest"})["answer"]["track_record"]
    assert tr["days"][2] == {"date": D[4].isoformat(), "pick": "Y", "outcome": "no report"}

def test_real_lasalgaon_red_accounting(real):
    a = plan_trucks(real, {"commodity": "Onion", "origin": "Lasalgaon", "quantity_qtl": 160,
                           "max_trucks_per_mandi": 1, "variety": "Red"})["answer"]
    tr = a["track_record"]
    assert (tr["decision_days"], tr["skipped"], tr["stayed_home"], tr["won"], tr["not_ahead"], tr["no_report"]) == (34, 2, 19, 6, 6, 1)
    assert tr["mean_gain"] == -3.39
