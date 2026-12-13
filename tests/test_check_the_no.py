"""Brief B27: "show how you'd check the new answer against the data". When the changed detail lands on what the
data does not have, the answer is a no, and a no has no rows to show. So each refusal says how to count the rows
it is about: a grep line anyone can run on data/prices.csv, with the number it prints, plus the CSV lines either
side of the gap. A command that always printed 0 would prove nothing, so these tests hold the patterns to every
mandi's real rows first."""
import datetime as dt
import re
import shlex
import shutil
import subprocess

import pytest

from conftest import ROOT, make_store
from mandi_desk import rule, tools
from mandi_desk.rule import check_trip_quote, plan_trucks

CSV = ROOT / "data" / "prices.csv"
PLAN = {"commodity": "Onion", "origin": "Lasalgaon", "quantity_qtl": 160, "variety": "Red", "truck_capacity_qtl": 70,
        "max_km": 150, "max_trucks_per_mandi": 1}
QUOTE = {"commodity": "Onion", "variety": "Red", "origin": "Vinchur", "destination": "Lasalgaon", "quantity_qtl": 20,
         "trip_cost_rs": 1400, "date_from": "2026-11-05", "date_to": "2026-11-11"}
DRILLS = {  # the four changed details of the README examples that end in a no, plus Q2 for tomato
    "Q1 on 10 Nov": (tools.get_prices, {"commodity": "Onion", "market": "Lasalgaon", "variety": "Red", "date": "2026-11-10"}),
    "Q1 for tomato": (tools.get_prices, {"commodity": "Tomato", "market": "Lasalgaon", "date": "2026-12-10"}),
    "Q2 as of 11 Nov": (plan_trucks, {**PLAN, "as_of": "2026-11-11"}),
    "Q2 for tomato": (plan_trucks, {k: v for k, v in PLAN.items() if k != "variety"} | {"commodity": "Tomato"}),
    "the quote over 5 to 11 Nov": (check_trip_quote, QUOTE),
}


@pytest.fixture(scope="module")
def text():
    return CSV.read_text(encoding="utf-8")


def run(cmd: str, text: str) -> int:
    """What the shown command prints, by grep -F's own rule: a line passes a stage if it contains any -e string."""
    lines = text.splitlines()[1:]
    for stage in cmd.split(" | "):
        argv = shlex.split(stage)
        assert argv[0] == "grep" and "-F" in argv, stage
        pats = [argv[i + 1] for i, a in enumerate(argv) if a == "-e"]
        lines = [ln for ln in lines if any(p in ln for p in pats)]
    return len(lines)


def test_a_date_string_can_only_match_the_arrival_date(text):
    """The second grep looks for ',2026-11-10,'. Every line holds exactly one such string, its arrival date."""
    bad = [i for i, ln in enumerate(text.splitlines()[1:], 2) if len(re.findall(r",\d{4}-\d{2}-\d{2},", ln)) != 1]
    assert bad == []


def test_the_patterns_find_every_row_of_every_mandi_and_no_other(real, text):
    """For every mandi and produce it trades, the fixed strings of the check count exactly the CSV lines whose
    market maps to that mandi (the August renaming gave some mandis two names; some names hold commas and come
    in quotes)."""
    pairs = real.q("SELECT m.mandi, p.commodity, count(*) FROM prices p JOIN (SELECT DISTINCT mandi, market FROM markets) m "
                   "USING (market) GROUP BY 1, 2 ORDER BY 1, 2")
    assert len(pairs) > 150
    wrong = []
    for mandi, c, n in pairs:
        got = sum(text.count(f",{rule._csv(mk)},{rule._csv(c)},") for mk in rule.raw_markets(real, mandi))
        if got != n:
            wrong.append((mandi, c, n, got))
    assert wrong == []
    quoted = [mk for (mk,) in real.q("SELECT DISTINCT market FROM markets") if "," in mk]
    assert quoted, "the data has names with commas; the patterns must quote them as the CSV does"


@pytest.mark.parametrize("name", list(DRILLS))
def test_each_no_in_the_drills_says_how_to_count_what_is_missing(real, text, name):
    fn, args = DRILLS[name]
    env = fn(real, args)
    assert env["answer"] is None
    assert env["checks"], "a refusal gives at least one line to check it"
    for k in env["checks"]:
        assert k["prints"] == 0 == run(k["cmd"], text), (k["cmd"], k["prints"])
        assert k["cmd"].startswith("grep ") and " data/prices.csv" in k["cmd"] and k["counts"]
    lines = env["lines_used"]
    assert lines and env["facts"][-1]["lines"] == lines, "the reason fact carries the rows it points to"
    rows = text.splitlines()
    assert all(0 < ln <= len(rows) for ln in lines)


def test_the_check_is_not_vacuous_move_the_date_to_a_report_day_and_it_counts_rows(real, text):
    """Q1 on 10 Nov prints 0. The same line with 4 Nov, Lasalgaon's last report before the gap, counts its rows."""
    env = tools.get_prices(real, DRILLS["Q1 on 10 Nov"][1])
    cmd = env["checks"][0]["cmd"]
    assert run(cmd, text) == 0
    assert run(cmd.replace(",2026-11-10,", ",2026-11-04,"), text) == 2
    assert run(cmd.replace(",2026-11-10,", ",2026-11-13,"), text) == 2


def test_the_rows_either_side_of_the_gap_are_the_last_and_next_reports(real, text):
    env = tools.get_prices(real, DRILLS["Q1 on 10 Nov"][1])
    assert "last report before: 4 Nov 2026, next after: 13 Nov 2026" in env["reason"]
    rows = text.splitlines()
    mine = [rows[ln - 1] for ln in env["lines_used"] if "Lasalgaon,Onion," in rows[ln - 1] and ",APMC Lasalgaon," in rows[ln - 1]]
    assert sorted({r.split(",")[6] for r in mine}) == ["2026-11-04", "2026-11-13"]


def test_the_plan_counts_the_labels_it_reads(real, text):
    """A plan for Red reads Pole too (decision D1), so the count for Q2 as of 11 Nov covers both labels; the line
    also shows home's last Red report before the window (4 Nov)."""
    env = plan_trucks(real, DRILLS["Q2 as of 11 Nov"][1])
    k = env["checks"][0]
    assert ",Onion,Red," in k["cmd"] and ",Onion,Pole," in k["cmd"]
    assert [d for d in range(5, 12) if f",2026-11-{d:02}," in k["cmd"]] == list(range(5, 12))
    first = text.splitlines()[env["lines_used"][0] - 1]
    assert ",APMC Lasalgaon,Onion,Red," in first and ",2026-11-04," in first


def test_a_count_over_rows_with_a_quality_flag_says_so(tmp_path):
    """The count comes from every CSV line, flagged or not. The real data has no flagged row, so this builds one:
    home's only row in the window is Rs 50, under the Rs 100 floor, so the plan has no home price. The line then
    prints 1 and says the row carries a flag, rather than claiming 0."""
    d = dt.date(2026, 11, 10)
    st = make_store(tmp_path, [("Home", d, 50), ("Yard", d, 2000), ("Yard", d - dt.timedelta(days=1), 2100)],
                    {("Home", "Yard"): 10})
    env = plan_trucks(st, {"commodity": "Onion", "origin": "Home", "quantity_qtl": 70, "variety": "Red", "as_of": d.isoformat()})
    assert env["answer"] is None and "Home has no Red Onion price" in env["reason"]
    k = env["checks"][0]
    assert k["prints"] == 1 and "quality flag" in k["note"]
    assert run(k["cmd"], (tmp_path / "prices.csv").read_text(encoding="utf-8")) == 1


@pytest.mark.skipif(not shutil.which("grep"), reason="no grep on PATH")
@pytest.mark.parametrize("name", ["Q1 on 10 Nov", "Q2 as of 11 Nov", "Q1 for tomato"])
def test_the_line_as_shown_runs_in_grep_and_prints_what_it_says(real, name):
    """The shown line itself, run stage by stage through the real grep (no shell, so no shell differences)."""
    fn, args = DRILLS[name]
    k = fn(real, args)["checks"][0]
    out = None
    for stage in k["cmd"].split(" | "):
        out = subprocess.run(shlex.split(stage), cwd=ROOT, input=out, capture_output=True).stdout
    assert out.decode().strip() == str(k["prints"])
