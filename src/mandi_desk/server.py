"""The MCP server: five read-only tools over the mandi prices, and every cited row as a resource.

Run:  python -m mandi_desk.server            (stdio, for Claude Desktop or MCP Inspector)
      python -m mandi_desk.server --http     (Streamable HTTP on 127.0.0.1:8000/mcp, for the chat service)
"""
from __future__ import annotations

import argparse
import csv
import io
import json
from typing import Annotated, Literal, Optional

from mcp.server import MCPServer
from mcp.types import CallToolResult, TextContent, ToolAnnotations
from pydantic import Field

from . import rule, sheets, tools
from . import cards
from .db import store

RO = ToolAnnotations(read_only_hint=True, destructive_hint=False, idempotent_hint=True, open_world_hint=False)
INSTRUCTIONS = """Data: Agmarknet daily mandi prices for Maharashtra onion, tomato and potato, 1 Jun to 11 Dec 2026, in rupees per quintal (100 kg), with road distances between the mandis around Nashik. "Today" means 11 Dec 2026, the last date in the data; "tomorrow" means the next trading day.

Every result lists facts with ids. Use only those facts for numbers.
- "Where should my trucks go" is plan_trucks. Pass the manager's rules as its arguments ("at most one truck per mandi" is max_trucks_per_mandi=1). When the result has a track record, say honestly how the rule did.
- A transporter's quote is check_trip_quote: a price for the whole trip is trip_cost_rs, a price per quintal is trip_cost_rs_per_qtl. Never convert a per-km rate yourself. If the result has no_quote_reason, no quote meets the manager's rules: say so, say which rule fails and why in the tool's words, and never offer another figure as the quote that meets them.
- Call dataset_info before saying the data cannot answer something. Never forecast prices.
- If a result has answer null, explain its reason in plain words and suggest what can be asked instead."""
srv = MCPServer("mandi-desk", instructions=INSTRUCTIONS)

MODEL_ANSWER_KEYS = {
    "plan_trucks": ("plan", "plan_total_rs", "home_total_rs", "gain_rs", "no_home_price", "variety_note", "cap_cost_rs", "rule_cost_rs",
                    "close_calls"),
    "check_trip_quote": ("matched_dates", "rooms_rs", "unmatched", "quote_rs", "wins", "ties", "losses",
                         "max_quote_for_k_rs", "k_note", "break_even_quote_rs", "break_even_state", "rules",
                         "rules_state", "highest_quote_rs", "no_quote_reason"),
}


def model_view(tool: str, env: dict) -> dict:
    """What the model reads: the answer's shape, the facts (no lines), the rule, assumptions, coverage, reasons."""
    ans = env.get("answer")
    if isinstance(ans, dict) and tool in MODEL_ANSWER_KEYS:
        ans = {k: ans[k] for k in MODEL_ANSWER_KEYS[tool] if ans.get(k) is not None}
    elif isinstance(ans, dict) and tool == "get_prices":
        ans = {"mandi": ans["mandi"], "commodity": ans["commodity"],
               **({"asked_variety_not_reported": ans["asked_variety_not_reported"]}
                  if ans.get("asked_variety_not_reported") else {}),
               "rows": [{k: r[k] for k in ("date", "variety", "grade", "min", "max", "modal", "flag")}
                        for r in ans["rows"]]}
    elif isinstance(ans, dict) and tool == "compare_prices":
        ans = {"group_by": ans["group_by"], "stat": ans["stat"],
               "items": [{k: i[k] for k in ("group", "value", "reporting_days")} for i in ans["items"]],
               **({"not_ranked_other_labels": [{k: i[k] for k in ("mandi", "variety", "value", "vs_top", "reporting_days")}
                                               for i in ans["other_labels"]]} if ans.get("other_labels") else {})}
    view = {"answer": ans,
            "facts": [{k: f[k] for k in ("id", "label", "value", "unit")} for f in env.get("facts", [])],
            "rule": env.get("rule", ""),
            "assumptions": [a["chose"] + (f" ({a['other']})" if a.get("other") else "")
                            for a in env.get("assumptions", [])],
            "coverage": env.get("coverage", "")}
    if env.get("reason"):
        view["reason"] = env["reason"]
    exc = env.get("excluded") or []
    if exc:
        view["excluded"] = [f"{e.get('mandi') or 'line ' + str(e.get('line'))}: {e['reason']}" for e in exc[:8]]
        if len(exc) > 8:
            view["excluded"].append(f"and {len(exc) - 8} more")
    return view


HEADLINE = {  # numbers a follow-up compares across calls ("gain changed by ..."); the chat service reads these keys
    "plan_trucks": [["plan_total_rs", "plan total", "rs"], ["gain_rs", "gain over selling everything at home", "rs"]],
    "check_trip_quote": [["wins", "days the trip wins", "days"], ["break_even_quote_rs", "break-even quote", "rs"]],
}


def agreement(tool: str, args: dict, env: dict) -> dict:
    """N-version check (SPEC 19.1): an independent implementation recomputes the answer, when it is installed."""
    try:
        from .agree import compare
    except ImportError:
        return {"status": "unavailable"}
    try:
        return compare(tool, args, env)
    except Exception as e:                       # the check must never take the answer down
        return {"status": "error", "detail": f"{type(e).__name__}: {e}"[:200]}


def result(tool: str, env: dict, args: dict | None = None) -> CallToolResult:
    env = dict(env)
    env["resources"] = [f"mandi://prices/{ln}" for ln in (env.get("lines_used") or [])[:200]]
    if env.get("answer") is not None:
        env["headline"] = HEADLINE.get(tool, [])
        env["workbook"] = sheets.spec(tool, env)
        env["card"] = cards.card(tool, env)
        env["agreement"] = agreement(tool, args or {}, env)
    return CallToolResult(content=[TextContent(type="text", text=json.dumps(model_view(tool, env), ensure_ascii=False))],
                          structured_content=json.loads(json.dumps(env, default=str)))


def _csv(rows) -> str:
    out = io.StringIO()
    w = csv.writer(out, lineterminator="\n")
    for r in rows:
        w.writerow(["" if v is None else v for v in r])
    return out.getvalue().rstrip("\n")


Date = Annotated[Optional[str], Field(description="YYYY-MM-DD")]


@srv.tool(annotations=RO)
def dataset_info() -> CallToolResult:
    """What this data can and cannot answer: commodities and varieties with their dates, mandis and districts,
    the first and last date ("today" is the last date), and what is NOT in the data (for example arrival
    quantities). Call this before saying a question cannot be answered."""
    return result("dataset_info", tools.dataset_info(store()))


@srv.tool(annotations=RO)
def get_prices(
    commodity: Annotated[str, Field(description="Commodity, e.g. Onion, Tomato, Potato (kanda, pyaz, tamatar, batata also work)")],
    market: Annotated[str, Field(description="Mandi name, e.g. Lasalgaon, Pimpalgaon Baswant, Vinchur")],
    date: Annotated[Optional[str], Field(description="One day, YYYY-MM-DD")] = None,
    date_from: Annotated[Optional[str], Field(description="Start of a range, YYYY-MM-DD")] = None,
    date_to: Annotated[Optional[str], Field(description="End of a range, YYYY-MM-DD")] = None,
    variety: Annotated[Optional[str], Field(description="Variety, e.g. Red; all varieties if omitted")] = None,
    strict_variety: Annotated[bool, Field(description="True to use only rows with exactly this label (Pole is otherwise counted as Red)")] = False,
) -> CallToolResult:
    """Daily Agmarknet price rows (minimum, maximum and modal price in rupees per quintal) for one commodity at
    one mandi, on one date or a date range of up to two months. Each grade is its own row, as published."""
    a = {k: v for k, v in dict(commodity=commodity, market=market, date=date, date_from=date_from, date_to=date_to,
                                variety=variety, strict_variety=strict_variety).items() if v is not None}
    return result("get_prices", tools.get_prices(store(), a), a)


@srv.tool(annotations=RO)
def compare_prices(
    commodity: Annotated[str, Field(description="Commodity, e.g. Onion")],
    date_from: Annotated[str, Field(description="Start date, YYYY-MM-DD")],
    date_to: Annotated[str, Field(description="End date, YYYY-MM-DD")],
    group_by: Annotated[Literal["market", "district", "week"], Field(description="Compare mandis, districts or weeks")] = "market",
    variety: Annotated[Optional[str], Field(description="Variety; the most reported one if omitted")] = None,
    stat: Annotated[Literal["median", "mean", "max"], Field(description="Statistic of the daily modal prices")] = "median",
    limit: Annotated[int, Field(description="Number of groups to return, highest first", ge=1, le=50)] = 10,
    district: Annotated[Optional[str], Field(description="Only mandis in this district, e.g. Nashik")] = None,
) -> CallToolResult:
    """Rank mandis or districts (or list weeks) by one commodity's price over a date range: which yard paid most
    for tomato in November? Uses each mandi's daily price (the median of that day's rows)."""
    a = {k: v for k, v in dict(commodity=commodity, date_from=date_from, date_to=date_to, group_by=group_by,
                                variety=variety, stat=stat, limit=limit, district=district).items() if v is not None}
    return result("compare_prices", tools.compare_prices(store(), a), a)


@srv.tool(annotations=RO)
def plan_trucks(
    commodity: Annotated[str, Field(description="Commodity, e.g. Onion")],
    origin: Annotated[str, Field(description="The FPO's home mandi, e.g. Lasalgaon")],
    quantity_qtl: Annotated[float, Field(description="Total quantity to sell, in quintals", gt=0, le=5000)],
    variety: Annotated[Optional[str], Field(description="Variety; the most reported one in reach if omitted")] = None,
    strict_variety: Annotated[bool, Field(description="True to use only rows labelled exactly this variety (Pole otherwise counts as Red)")] = False,
    truck_capacity_qtl: Annotated[float, Field(description="Quintals one truck carries", gt=0, le=500)] = 70,
    truck_cost_rs_per_km: Annotated[float, Field(description="Truck hire in rupees per km of road, loaded one way", ge=0)] = 80,
    max_km: Annotated[float, Field(description="Only mandis within this road distance of the origin", gt=0)] = 150,
    max_trucks_per_mandi: Annotated[Optional[int], Field(description="The manager's spreading rule, e.g. 1 for 'at most one truck per mandi'; never applies to the origin; no limit if omitted", ge=1)] = None,
    min_winning_days: Annotated[Optional[int], Field(description="The manager's rule: only send a truck where that trip beat selling at home on at least this many of the window's days", ge=1)] = None,
    commission_pct: Annotated[Optional[float], Field(description="Commission percent; onion 4, tomato and potato 6 if omitted", ge=0, le=20)] = None,
    commission_paid_by_seller: Annotated[bool, Field(description="True if the seller pays the commission (by default the buyer does)")] = False,
    handling_rs_per_qtl: Annotated[float, Field(description="Weighing, hamali and unloading, rupees per quintal", ge=0)] = 7,
    estimator: Annotated[Literal["latest", "median"], Field(description="Expected price: the latest report in the window, or the window's median")] = "latest",
    days: Annotated[int, Field(description="Window length in days, ending on as_of", ge=2, le=30)] = 7,
    min_reporting_days: Annotated[int, Field(description="A mandi must have reported on at least this many days of the window", ge=1, le=30)] = 4,
    as_of: Annotated[Optional[str], Field(description="Plan from prices up to this date, YYYY-MM-DD; the last date in the data if omitted")] = None,
) -> CallToolResult:
    """Where should each truck go on the next trading day? Sell at the home mandi or drive to another mandi in
    reach, after commission, handling and the truck trip. Exact best plan under the manager's rules, its gain over
    selling everything at home, what each rule costs, close calls, how far each price can fall before the plan
    changes, and the rule's track record on history (one truck, and this whole plan). If the home mandi has no
    price (it does not trade this produce, or did not report in the window), selling at home is not an option:
    the plan uses the other mandis in reach and says there is no gain over home to report."""
    a = {k: v for k, v in dict(commodity=commodity, origin=origin, quantity_qtl=quantity_qtl, variety=variety,
                                strict_variety=strict_variety, truck_capacity_qtl=truck_capacity_qtl,
                                truck_cost_rs_per_km=truck_cost_rs_per_km, max_km=max_km,
                                max_trucks_per_mandi=max_trucks_per_mandi, min_winning_days=min_winning_days,
                                commission_pct=commission_pct, commission_paid_by_seller=commission_paid_by_seller,
                                handling_rs_per_qtl=handling_rs_per_qtl, estimator=estimator, days=days,
                                min_reporting_days=min_reporting_days, as_of=as_of).items() if v is not None}
    return result("plan_trucks", rule.plan_trucks(store(), a), a)


@srv.tool(annotations=RO)
def check_trip_quote(
    commodity: Annotated[str, Field(description="Commodity, e.g. Onion")],
    origin: Annotated[str, Field(description="Where the produce would otherwise be sold, e.g. Vinchur")],
    destination: Annotated[str, Field(description="Where the truck would go, e.g. Lasalgaon")],
    quantity_qtl: Annotated[float, Field(description="Quintals on the truck", gt=0, le=500)],
    trip_cost_rs: Annotated[Optional[float], Field(description="The whole extra trip cost in rupees (not per km, not per quintal)", ge=0)] = None,
    trip_cost_rs_per_qtl: Annotated[Optional[float], Field(description="The trip cost per quintal, if quoted that way; give this or trip_cost_rs, not both", ge=0)] = None,
    date_from: Date = None,
    date_to: Date = None,
    variety: Annotated[Optional[str], Field(description="Variety; the most reported one if omitted")] = None,
    strict_variety: Annotated[bool, Field(description="True to use only rows labelled exactly this variety")] = False,
    min_winning_days: Annotated[Optional[int], Field(description="Find the highest quote that still beats home on at least this many days", ge=1)] = None,
    require_break_even_total: Annotated[bool, Field(description="True if the trips together must not lose money")] = False,
) -> CallToolResult:
    """A transporter quotes a price for one trip. On the days both yards reported (the 7 days to the last date
    unless given), would that trip have beaten selling at home? Wins, ties and losses per day, the highest
    whole-rupee quote that meets the manager's rules, and the break-even quote. Each rule is feasible (it has a
    highest quote), impossible (even a free trip fails it) or short of matched days; when any rule is not feasible
    there is no quote that meets them all, and the result says which rule fails and why."""
    a = {k: v for k, v in dict(commodity=commodity, origin=origin, destination=destination, quantity_qtl=quantity_qtl,
                                trip_cost_rs=trip_cost_rs, trip_cost_rs_per_qtl=trip_cost_rs_per_qtl,
                                date_from=date_from, date_to=date_to, variety=variety, strict_variety=strict_variety,
                                min_winning_days=min_winning_days,
                                require_break_even_total=require_break_even_total).items() if v is not None}
    return result("check_trip_quote", rule.check_trip_quote(store(), a), a)


@srv.resource("mandi://prices/{line}", name="price_row", mime_type="text/csv",
              description="One row of data/prices.csv by its line number (line 1 is the header)")
def price_row(line: str) -> str:
    n = int(line)
    s = store()
    hdr = "line,state,district,market,commodity,variety,grade,arrival_date,min_price,max_price,modal_price"
    r = s.q("SELECT * FROM prices WHERE line = ?", [n])
    if not r:
        return f"no line {n} in prices.csv"
    return _csv([hdr.split(","), r[0]])


@srv.resource("mandi://rows/{+lines}", name="price_rows", mime_type="text/csv",
              description="Several rows of data/prices.csv by line number, comma-separated (at most 2000)")
def price_rows(lines: str) -> str:
    want = sorted({int(x) for x in lines.split(",") if x.strip().isdigit()})[:2000]
    hdr = "line,state,district,market,commodity,variety,grade,arrival_date,min_price,max_price,modal_price"
    rows = store().q("SELECT * FROM prices WHERE list_contains(?, line) ORDER BY line", [want]) if want else []
    return _csv([hdr.split(",")] + rows)


@srv.resource("mandi://dataset/names", name="mandi_names", mime_type="application/json",
              description="Every name a mandi goes by in the data (lower-cased) mapped to the mandi")
def mandi_names() -> str:
    return json.dumps(tools.name_map(store()), ensure_ascii=False)


@srv.resource("mandi://dataset/keyterms", name="speech_keyterms", mime_type="application/json",
              description="Up to 50 words a speech recogniser should expect: spoken yard names and produce words")
def speech_keyterms() -> str:
    return json.dumps(tools.keyterms(store()), ensure_ascii=False)


@srv.resource("mandi://dataset/readme", name="dataset_readme", mime_type="text/markdown",
              description="How the data was fetched and every quirk measured in it")
def dataset_readme() -> str:
    return (store().data_dir / "README.md").read_text(encoding="utf-8")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--http", action="store_true")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8000)
    ap.add_argument("--allowed-hosts", default="", help="Host headers to accept, e.g. mcp:*,localhost:* (docker)")
    args = ap.parse_args()
    store()                                    # build the database before the first request
    if args.http:
        security = None
        if args.allowed_hosts:
            from mcp.server.transport_security import TransportSecuritySettings
            hosts = [h.strip() for h in args.allowed_hosts.split(",") if h.strip()]
            security = TransportSecuritySettings(enable_dns_rebinding_protection=True, allowed_hosts=hosts,
                                                 allowed_origins=[f"http://{h}" for h in hosts])
        srv.run("streamable-http", host=args.host, port=args.port, json_response=True, stateless_http=True,
                transport_security=security)
    else:
        srv.run("stdio")


if __name__ == "__main__":
    main()
