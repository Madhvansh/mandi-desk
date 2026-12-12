"""Excel download with live formulas: the receipt as a spreadsheet the manager can audit and edit.

Sheet "Rows" holds the exact CSV rows used, with their line numbers. The calculation sheets refer to
those cells, so changing a cost on the "Inputs" sheet recomputes the plan in the spreadsheet itself.
"""
from __future__ import annotations

import io
from collections import defaultdict

from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill
from openpyxl.utils import get_column_letter

from .db import Store

BOLD = Font(bold=True)
INPUT = PatternFill("solid", fgColor="FFF4CC")


def _rows_sheet(wb: Workbook, s: Store, lines: list[int]):
    ws = wb.active
    ws.title = "Rows"
    hdr = ["line", "date", "market", "mandi", "commodity", "variety", "grade", "min_price", "max_price", "modal_price"]
    ws.append(hdr)
    for c in ws[1]:
        c.font = BOLD
    where = {}
    if lines:
        got = s.q("SELECT p.line, p.arrival_date, p.market, m.mandi, p.commodity, p.variety, p.grade, p.min_price, "
                  "p.max_price, p.modal_price FROM prices p JOIN (SELECT DISTINCT market, mandi FROM markets) m "
                  "USING (market) WHERE list_contains(?, p.line) ORDER BY p.line", [sorted(set(lines))])
        for r in got:
            ws.append([r[0], r[1].isoformat(), *r[2:]])
            where[r[0]] = ws.max_row
    ws.freeze_panes = "A2"
    return where


def _modal_ref(where: dict, lines: list[int]) -> str:
    cells = [f"Rows!J{where[ln]}" for ln in lines if ln in where]
    if not cells:
        return "NA()"
    return cells[0] if len(cells) == 1 else f"MEDIAN({','.join(cells)})"


def workbook_for(tool: str, env: dict, s: Store) -> bytes:
    wb = Workbook()
    lines = env.get("lines_used") or []
    if tool == "plan_trucks":
        for t in env["answer"]["trucks"]:
            lines = lines + (next((f["lines"] for f in env["facts"] if f["id"] == t["fact_expected"]), []) or [])
    where = _rows_sheet(wb, s, lines)
    inp = env.get("inputs", {})
    if tool == "plan_trucks" and env.get("answer"):
        wi = wb.create_sheet("Inputs")
        params = [("Truck cost per km (₹)", inp.get("truck_cost_rs_per_km", 80)),
                  ("Handling per quintal (₹)", inp.get("handling_rs_per_qtl", 7)),
                  ("Commission paid by seller (1 = yes)", 1 if inp.get("commission_paid_by_seller") else 0),
                  ("Commission %", inp.get("commission_pct", 4))]
        for i, (k, v) in enumerate(params, start=1):
            wi.cell(i, 1, k)
            wi.cell(i, 2, v).fill = INPUT
        wp = wb.create_sheet("Plan")
        hdr = ["truck", "mandi", "quantity (qtl)", "road km", "expected price (₹/qtl)", "net per quintal",
               "trip cost (₹)", "load value (₹)"]
        wp.append(hdr)
        for c in wp[1]:
            c.font = BOLD
        facts = {f["id"]: f for f in env["facts"]}
        for t in env["answer"]["trucks"]:
            r = wp.max_row + 1
            exp_lines = facts[t["fact_expected"]].get("lines", [])
            wp.cell(r, 1, t["truck"])
            wp.cell(r, 2, t["mandi"])
            wp.cell(r, 3, t["qtl"])
            wp.cell(r, 4, t["road_km"])
            wp.cell(r, 5, f"={_modal_ref(where, exp_lines)}" if inp.get("estimator", "latest") == "latest"
                    else t["expected_price"])
            wp.cell(r, 6, f"=E{r}*(1-Inputs!B3*Inputs!B4/100)-Inputs!B2")
            wp.cell(r, 7, f"=Inputs!B1*D{r}")
            wp.cell(r, 8, f"=C{r}*F{r}-G{r}")
        last = wp.max_row
        wp.cell(last + 2, 7, "Plan total").font = BOLD
        wp.cell(last + 2, 8, f"=SUM(H2:H{last})")
        home = [t for t in env["answer"]["trucks"] if t["mandi"] == inp.get("origin")]
        q_total = sum(t["qtl"] for t in env["answer"]["trucks"])
        wp.cell(last + 3, 7, f"All {q_total} qtl at {inp.get('origin')}").font = BOLD
        home_net = None
        for cand in env["answer"]["candidates"]:
            if cand["mandi"] == inp.get("origin"):
                home_net = cand["net_per_qtl"]
        wp.cell(last + 3, 8, f"={q_total}*{home_net}" if not home else f"={q_total}*F{1 + env['answer']['trucks'].index(home[0]) + 1}")
        wp.cell(last + 4, 7, "Gain").font = BOLD
        wp.cell(last + 4, 8, f"=H{last + 2}-H{last + 3}")
        wp.cell(last + 6, 1, "Python's answer (to compare): plan total " + str(env["answer"]["plan_total_rs"])
                + ", gain " + str(env["answer"]["gain_rs"]))
    elif tool == "check_trip_quote" and env.get("answer"):
        wd = wb.create_sheet("Days")
        a = env["answer"]
        wd.append(["Quantity (qtl)", inp.get("quantity_qtl")])
        wd.append(["Quote for the whole trip (₹)", a.get("quote_rs") or 0])
        wd.append(["Handling per quintal (₹)", inp.get("handling_rs_per_qtl", 7)])
        wd["B2"].fill = INPUT
        wd.append([])
        wd.append(["date", "home price", "destination price", "room for freight (₹)", "beats home at the quote?"])
        for c in wd[5]:
            c.font = BOLD
        for d in a["days"]:
            r = wd.max_row + 1
            wd.cell(r, 1, d["date"])
            wd.cell(r, 2, f"={_modal_ref(where, d['home_lines'])}")
            wd.cell(r, 3, f"={_modal_ref(where, d['dest_lines'])}")
            wd.cell(r, 4, f"=$B$1*(C{r}-B{r})")
            wd.cell(r, 5, f'=IF(D{r}>$B$2,"win",IF(D{r}=$B$2,"tie","loss"))')
        last = wd.max_row
        wd.cell(last + 2, 1, "Wins").font = BOLD
        wd.cell(last + 2, 2, f'=COUNTIF(E6:E{last},"win")')
        wd.cell(last + 3, 1, "Break-even quote (₹)").font = BOLD
        wd.cell(last + 3, 2, f"=FLOOR(SUM(D6:D{last})/COUNT(D6:D{last}),1)")
        if inp.get("min_winning_days"):
            k = int(inp["min_winning_days"])
            wd.cell(last + 4, 1, f"Highest quote for {k} wins (₹)").font = BOLD
            wd.cell(last + 4, 2, f"=CEILING(LARGE(D6:D{last},{k}),1)-1")
    for ws in wb.worksheets:
        for i, col in enumerate(ws.columns, start=1):
            ws.column_dimensions[get_column_letter(i)].width = max(10, min(40, max(len(str(c.value or "")) for c in col) + 2))
    bio = io.BytesIO()
    wb.save(bio)
    return bio.getvalue()
