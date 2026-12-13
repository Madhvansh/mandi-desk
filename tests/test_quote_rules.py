"""The transporter's quote under the manager's own rules, on real rows that can be checked by hand.

Vinchur to Lasalgaon, 20 quintals of Red onion, 5 to 11 Dec 2026. Both yards reported on six days (6 Dec has no
pair). Room for freight on a day = 20 x (Lasalgaon price - Vinchur price): 0, 3000, 2000, 1000, -2000, 0.

A rule the manager sets is feasible (it has a highest whole-rupee quote of zero or more), impossible (even a free
trip fails it) or short of matched days. "The highest quote that meets all your rules" exists only when every rule
is feasible. Before this test, four winning days plus break-even published 666 as meeting both, though no quote
can win four of these days."""
import csv
import io
import pathlib

from openpyxl import load_workbook

from mandi_desk import server
from mandi_desk.export import lines_needed, render
from mandi_desk.rule import check_trip_quote
from xlcalc import Book

BASE = {"commodity": "Onion", "variety": "Red", "origin": "Vinchur", "destination": "Lasalgaon", "quantity_qtl": 20,
        "date_from": "2026-12-05", "date_to": "2026-12-11"}
ROOMS = [0, 3000, 2000, 1000, -2000, 0]
COMBINED = "Highest quote that meets all your rules"


def quote(real, **more):
    return check_trip_quote(real, {**BASE, **more})["answer"]


def workbook_cell(real, args, label_start):
    """The value Excel would show beside a footer label of the Days sheet."""
    env = server.result("check_trip_quote", check_trip_quote(real, args), args).structured_content
    keep = server.store
    server.store = lambda: real
    try:
        rows_csv = server.price_rows(",".join(str(x) for x in lines_needed(env)))
    finally:
        server.store = keep
    raw = render(env, rows_csv)
    sheet, book = load_workbook(io.BytesIO(raw))["Days"], Book(load_workbook(io.BytesIO(raw)))
    (row,) = [r for r in range(1, sheet.max_row + 1) if str(sheet.cell(r, 1).value or "").startswith(label_start)]
    return env, book.value("Days", "B", row)


def test_the_rooms_come_from_twelve_csv_rows():
    """By hand: the modal price on these lines of data/prices.csv, Lasalgaon minus Vinchur, times 20 quintals."""
    path = pathlib.Path(__file__).resolve().parents[1] / "data" / "prices.csv"
    with open(path, encoding="utf-8", newline="") as fh:
        modal = {n: float(r[-1]) for n, r in enumerate(csv.reader(fh), 1) if n > 1}
    vinchur = [25542, 25758, 25894, 26034, 26163, 26287]
    lasalgaon = [25530, 25740, 25875, 26019, 26148, 26274]
    assert [20 * (modal[b] - modal[a]) for a, b in zip(vinchur, lasalgaon)] == ROOMS


def test_the_six_days_and_the_1400_quote(real):
    a = quote(real, trip_cost_rs=1400)
    assert a["rooms_rs"] == ROOMS and "2026-12-06" not in a["matched_dates"] and len(a["matched_dates"]) == 6
    assert (a["wins"], a["ties"], a["losses"], a["sum_rs"]) == (2, 0, 4, -4400)
    per_qtl = quote(real, trip_cost_rs_per_qtl=70)            # 70 a quintal for 20 quintals is the same 1400
    assert (per_qtl["wins"], per_qtl["losses"], per_qtl["sum_rs"]) == (2, 4, -4400)
    assert "rules_state" not in a and "highest_quote_rs" not in a     # no rule was set, so nothing is combined


def test_three_winning_days_alone(real):
    a = quote(real, trip_cost_rs=1400, min_winning_days=3)
    assert a["max_quote_for_k_rs"] == 999 and a["rules_state"] == "feasible" and a["highest_quote_rs"] == 999
    assert quote(real, trip_cost_rs=999)["wins"] == 3
    at_1000 = quote(real, trip_cost_rs=1000)                  # at 1000 the third day only ties
    assert (at_1000["wins"], at_1000["ties"]) == (2, 1)


def test_three_winning_days_and_break_even(real):
    args = {**BASE, "trip_cost_rs": 1400, "min_winning_days": 3, "require_break_even_total": True}
    a = check_trip_quote(real, args)["answer"]
    assert a["break_even_quote_rs"] == 666 and a["rules_state"] == "feasible" and a["highest_quote_rs"] == 666
    assert quote(real, trip_cost_rs=666)["sum_rs"] == 4       # six trips at 666 leave 4 rupees
    assert quote(real, trip_cost_rs=667)["sum_rs"] == -2      # at 667 they lose 2
    env, cell = workbook_cell(real, args, COMBINED)
    assert cell == 666 and "Highest quote meeting all rules" in [t["label"] for t in env["card"]["totals"]]


def test_four_winning_days_cannot_be_met_so_no_combined_quote_exists_anywhere(real):
    args = {**BASE, "trip_cost_rs": 1400, "min_winning_days": 4, "require_break_even_total": True}
    e = check_trip_quote(real, args)
    a = e["answer"]
    assert a["rules_state"] == "impossible" and a.get("highest_quote_rs") is None and a["max_quote_for_k_rs"] is None
    assert [r["state"] for r in a["rules"]] == ["impossible", "feasible"]
    assert not any(f["label"].startswith(COMBINED) for f in e["facts"])
    assert a["break_even_quote_rs"] == 666                    # the part that is true stays
    why = a["no_quote_reason"]
    assert "at least 4 days" in why and "only 3 of the 6 matched days" in why and "even a free trip" in why
    assert [f["value"] for f in e["facts"] if f["unit"] == "text" and f["value"] == why]   # a fact the reply can cite
    env, cell = workbook_cell(real, args, COMBINED)
    assert isinstance(cell, str) and cell.startswith("none")          # words in the workbook, never a number
    card = env["card"]
    assert "Highest quote meeting all rules" not in [t["label"] for t in card["totals"]] and card["note"] == why
    view = server.model_view("check_trip_quote", env)["answer"]       # what the model is given to write from
    assert view["rules_state"] == "impossible" and "highest_quote_rs" not in view and view["no_quote_reason"] == why


def test_seven_days_asked_but_only_six_matched(real):
    args = {**BASE, "trip_cost_rs": 1400, "min_winning_days": 7, "require_break_even_total": True}
    e = check_trip_quote(real, args)
    a = e["answer"]
    assert a["rules_state"] == "short_history" and a.get("highest_quote_rs") is None
    assert "only 6 days" in a["no_quote_reason"] and "fewer than the 7" in a["no_quote_reason"]
    assert not any(f["label"].startswith(COMBINED) for f in e["facts"])
    _, cell = workbook_cell(real, args, COMBINED)
    assert isinstance(cell, str)


def test_the_yards_reversed_cannot_break_even_at_any_quote(real):
    args = {**BASE, "origin": "Lasalgaon", "destination": "Vinchur", "trip_cost_rs": 1400,
            "require_break_even_total": True}
    e = check_trip_quote(real, args)
    a = e["answer"]
    assert a["rooms_rs"] == [-r for r in ROOMS] and sum(a["rooms_rs"]) == -4000
    assert a["break_even_state"] == "impossible" and a["break_even_quote_rs"] is None
    assert a["rules_state"] == "impossible" and a.get("highest_quote_rs") is None
    assert "even if the truck is free" in a["no_quote_reason"]
    # a quote is a charge: no fact may offer a negative one
    assert not [f for f in e["facts"] if "quote" in f["label"].lower() and isinstance(f["value"], (int, float))
                and not isinstance(f["value"], bool) and f["value"] < 0]
    _, cell = workbook_cell(real, args, "Break-even quote")
    assert isinstance(cell, str) and cell.startswith("none")


def test_the_week_before(real):
    a = quote(real, trip_cost_rs=1400, date_from="2026-11-28", date_to="2026-12-04")
    assert a["rooms_rs"] == [10000, 4000, 1500, 1500, 20] and len(a["matched_dates"]) == 5
    assert (a["wins"], a["losses"], a["sum_rs"]) == (4, 1, 10020)
