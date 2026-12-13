"""Spreadsheet plans for tool answers (server side): the receipt as live formulas.

The MCP server knows how each answer was computed, so it describes the spreadsheet. The chat service only
writes the file; it computes nothing and names no tool. Formulas may use these placeholders:

  {{row:LINE}}   the modal price cell of CSV line LINE (the service fetches rows via mandi://rows/{lines})
  {{in:KEY}}     the input cell KEY on the Inputs sheet
  {r}            this row; {first} and {last} are the first and last body rows; {foot1}, {foot2}... footer rows
"""
from __future__ import annotations

NET = "=E{r}*(1-{{in:seller_pays}}*{{in:comm}}/100)-{{in:handling}}"


def _price(lines: list[int]) -> str | None:
    """A day's price is the median of that day's modal prices (one row per grade), as the tool computes it."""
    refs = [f"{{{{row:{ln}}}}}" for ln in sorted(lines)]
    if not refs:
        return None
    return "=" + (refs[0] if len(refs) == 1 else f"MEDIAN({','.join(refs)})")


def spec(tool: str, env: dict) -> dict | None:
    ans = env.get("answer")
    if not isinstance(ans, dict):
        return None
    if tool == "plan_trucks":
        return _plan(ans, env.get("inputs", {}))
    if tool == "check_trip_quote":
        return _quote(ans, env.get("inputs", {}))
    return None


def _plan(ans: dict, inp: dict) -> dict:
    latest = inp.get("estimator", "latest") == "latest"
    cand = {c["mandi"]: c for c in ans.get("candidates", [])}
    origin = inp.get("origin")
    body = []
    for t in ans["trucks"]:
        price = _price(cand.get(t["mandi"], {}).get("latest_lines", [])) if latest else None
        body.append([t["truck"], t["mandi"], t["qtl"], t["road_km"], price or t["expected_price"], NET,
                     "={{in:per_km}}*D{r}", "=C{r}*F{r}-G{r}"])
    q_total = round(sum(t["qtl"] for t in ans["trucks"]), 6)
    no_home = bool(ans.get("no_home_price"))      # decision D8: no home row, no gain
    home = cand.get(origin, {})
    home_price = (_price(home.get("latest_lines", [])) if latest else None) or home.get("expected_price")
    return {
        "inputs": [["per_km", "Truck cost per km of road (₹)", inp.get("truck_cost_rs_per_km")],
                   ["handling", "Handling per quintal (₹)", inp.get("handling_rs_per_qtl")],
                   ["seller_pays", "Commission paid by the seller (1 = yes, 0 = no)",
                    1 if inp.get("commission_paid_by_seller") else 0],
                   ["comm", "Commission %", inp.get("commission_pct")]],
        "sheets": [{
            "name": "Plan",
            "header": ["truck", "mandi", "quantity (qtl)", "road km", "expected price (₹/qtl)",
                       "net per quintal (₹)", "trip cost (₹)", "load value (₹)"],
            "body": body,
            "footer": ([["", "Plan total", "", "", "", "", "", "=SUM(H{first}:H{last})"]] if no_home else
                       [["", "Plan total", "", "", "", "", "", "=SUM(H{first}:H{last})"],
                        ["", f"Everything sold at {origin}", q_total, 0, home_price, NET, 0, "=C{r}*F{r}-G{r}"],
                        ["", "Gain from the plan", "", "", "", "", "", "=H{foot1}-H{foot2}"]]),
            "note": ((f"Change a yellow cell on the Inputs sheet and the plan recomputes. The tool's answer: plan total "
                      f"₹{ans['plan_total_rs']}" + (f", gain ₹{ans['gain_rs']}" if not no_home else "")
                      + ". Prices are the median of the latest reported day's rows on the Rows sheet." if latest else
                      f"Median estimator: expected prices are the tool's values. The tool's answer: plan total "
                      f"₹{ans['plan_total_rs']}" + (f", gain ₹{ans['gain_rs']}." if not no_home else "."))
                     + (f" {origin} has no price for this produce in the window, so there is no home row and no gain."
                        if no_home else "")),
        }],
    }


def _quote(ans: dict, inp: dict) -> dict:
    """A rule that no quote can meet shows words, never a number: a cell here is a quote someone may be charged, so
    it is a whole rupee of zero or more or it is text. The combined row is a number only when every rule is."""
    k = inp.get("min_winning_days")
    need_total = bool(inp.get("require_break_even_total"))
    rng = "D{first}:D{last}"
    footer = [["Days the trip wins", '=COUNTIF(E{first}:E{last},"win")'],
              ["Break-even quote (₹): average room, rounded down",
               f'=IF(SUM({rng})<0,"none, even a free trip loses money over these days",INT(AVERAGE({rng})))']]
    if k:
        footer.append([f"Highest whole-rupee quote that wins on {k} days (₹)",
                       f'=IF({k}>COUNT({rng}),"cannot be judged, fewer than {k} matched days",'
                       f'IF(LARGE({rng},{k})<=0,"none, even a free trip wins on fewer than {k} days",'
                       f'-INT(-LARGE({rng},{k}))-1))'])
    if k or need_total:
        cells = (["B{foot2}"] if need_total else []) + (["B{foot3}"] if k else [])
        ok = f"ISNUMBER({cells[0]})" if len(cells) == 1 else "AND(" + ",".join(f"ISNUMBER({c})" for c in cells) + ")"
        best = cells[0] if len(cells) == 1 else "MIN(" + ",".join(cells) + ")"
        footer.append(["Highest quote that meets all your rules (₹)",
                       f'=IF({ok},{best},"none, a rule above has no quote that meets it")'])
    body = [[d["date"], _price(d["home_lines"]), _price(d["dest_lines"]), "={{in:qty}}*(C{r}-B{r})",
             '=IF(D{r}>{{in:quote}},"win",IF(D{r}={{in:quote}},"tie","loss"))'] for d in ans.get("days", [])]
    return {
        "inputs": [["qty", "Quintals on the truck", inp.get("quantity_qtl")],
                   ["quote", "Transporter's quote for the whole trip (₹)", ans.get("quote_rs") or 0]],
        "sheets": [{
            "name": "Days",
            "header": ["date", f"{inp.get('origin')} price (₹/qtl)", f"{inp.get('destination')} price (₹/qtl)",
                       "room for freight (₹)", "beats home at the quote?"],
            "body": body, "footer": footer,
            "note": "Room for freight = quintals × (destination price − home price), on days both yards reported."
                    + (f" The tool's answer: {ans['no_quote_reason']}" if ans.get("no_quote_reason") else ""),
        }],
    }
