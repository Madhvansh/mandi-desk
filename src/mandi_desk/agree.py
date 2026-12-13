"""N-version check (SPEC 19.1). A second implementation, checker/check_answer.py, was written by a separate
agent from the spec and the CSVs alone (pandas, no DuckDB, never shown this code). It recomputes each answer
from the inputs this server resolved (variety, origin, date, defaults), so the two can be compared number by
number. Resolution choices themselves are shown to the user as assumptions; this check is about the arithmetic
and the data handling.

compare(tool, args, env) is called by the MCP server for each answer; it needs pandas, else "unavailable".
compare_results(tool, env, theirs) is the pure comparison, also used by scripts/differential.py.
"""
from __future__ import annotations

import importlib.util
import threading
import time
from pathlib import Path

CHECKER = Path(__file__).resolve().parents[2] / "checker" / "check_answer.py"
_lock = threading.Lock()
_state: dict = {}
MONEY_TOL = 0.011


def load_checker(data_dir: Path | None = None):
    with _lock:
        if "error" in _state:
            raise ImportError(_state["error"])
        if "mod" not in _state:
            try:
                if not CHECKER.exists():
                    raise ImportError("checker/check_answer.py is not installed")
                spec = importlib.util.spec_from_file_location("mandi_checker", CHECKER)
                mod = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(mod)           # raises ImportError if pandas is missing
            except ImportError as e:
                _state["error"] = str(e)
                raise
            _state["mod"] = mod
            _state["ds"] = mod.load_dataset(data_dir or mod.DEFAULT_DATA_DIR)
    return _state["mod"], _state["ds"]


def checker_args(tool: str, args: dict, env: dict) -> dict:
    """The inputs as this server resolved them, in the checker's argument names (the spec's names)."""
    inp = dict(env.get("inputs") or {})
    if tool in ("plan_trucks", "check_trip_quote"):
        out = {k: v for k, v in inp.items() if v is not None}
    elif tool == "compare_prices":
        out = {**args, **{k: inp[k] for k in ("variety",) if inp.get(k)}}
    else:
        out = dict(args)
    return out


def compare(tool: str, args: dict, env: dict) -> dict:
    if tool == "dataset_info":
        return {"status": "not_checked"}
    try:
        from .db import store
        mod, ds = load_checker(store().data_dir)
    except ImportError as e:
        return {"status": "unavailable", "detail": str(e)[:120]}
    t0 = time.perf_counter()
    theirs = mod.check(tool, checker_args(tool, args, env), dataset=ds)
    out = compare_results(tool, env, theirs)
    out["ms"] = int((time.perf_counter() - t0) * 1000)
    return out


def _close(a, b, tol=MONEY_TOL) -> bool:
    if a is None or b is None:
        return a is None and b is None
    try:
        return abs(float(a) - float(b)) <= tol
    except (TypeError, ValueError):
        return a == b


def compare_results(tool: str, env: dict, theirs: dict) -> dict:
    ours = env.get("answer")
    diffs, checked = [], []

    def same(field, a, b, tol=MONEY_TOL):
        checked.append(field)
        if isinstance(a, (list, tuple)) or isinstance(b, (list, tuple)):
            ok = (a is not None and b is not None and len(a) == len(b)
                  and all(_close(x, y, tol) if not isinstance(x, (list, tuple)) else list(x) == list(y)
                          for x, y in zip(a, b)))
        else:
            ok = _close(a, b, tol)
        if not ok:
            diffs.append({"field": field, "ours": a, "theirs": b})

    their_null = bool(theirs.get("answer_null"))
    if ours is None or their_null:
        if (ours is None) != their_null:
            diffs.append({"field": "answers at all", "ours": "no answer" if ours is None else "answered",
                          "theirs": "no answer" if their_null else "answered",
                          "theirs_reason": theirs.get("reason")})
        return _verdict(["answers at all"], diffs)

    if tool == "get_prices":
        mine = sorted((r["line"], r["modal"]) for r in ours["rows"])
        their = sorted((r["line"], r["modal_price"]) for r in theirs.get("rows", []))
        same("rows (line, modal price)", [list(x) for x in mine], [list(x) for x in their])
    elif tool == "compare_prices":
        mine = [(i["group"], i["value"]) for i in ours["items"]]
        their = [(r["group"], r["price"]) for r in theirs.get("rows", [])][:len(mine)]
        if ours.get("group_by") != "week":
            same("groups in order", [g for g, _ in mine], [g for g, _ in their])
        same("values in order", [v for _, v in mine], [v for _, v in their])
    elif tool == "plan_trucks":
        key = lambda p: sorted((x["mandi"], round(float(x["qtl"]), 4)) for x in p)
        same("plan", [list(x) for x in key(ours["plan"])], [list(x) for x in key(theirs["plan"])])
        for f in ("plan_total_rs", "home_total_rs", "gain_rs"):
            same(f, ours.get(f), theirs.get(f))
        if ours.get("cap_cost_rs") is not None:
            same("cap_cost_rs", ours["cap_cost_rs"], theirs.get("cap_cost_rs"))
        if ours.get("rule_cost_rs") is not None:
            same("rule_cost_rs", ours["rule_cost_rs"], theirs.get("rule_cost_rs"))
        their_nb = {x["mandi"]: x for x in theirs.get("distance_to_next_best") or []}
        for x in ours.get("next_best") or []:
            t = their_nb.get(x["mandi"], {})
            if x.get("gap_rs_per_qtl") is not None:
                same(f"gap to next best, {x['mandi']}", x["gap_rs_per_qtl"], t.get("gap_rs_per_qtl"))
            # the checker's "price_drop_margin" is the fall before the mandi drops out entirely; ours is the fall
            # before the plan changes at all (it can lose one load first). They are the same quantity only when
            # dropping out is the first change, so compare them only then. Ours is brute-force tested.
            inp = env.get("inputs") or {}
            factor = (1 - float(inp.get("commission_pct") or 0) / 100) if inp.get("commission_paid_by_seller") else 1.0
            if (x.get("drop_margin_rs_per_qtl") is not None and x.get("gap_rs_per_qtl") is not None
                    and _close(x["drop_margin_rs_per_qtl"] * factor, x["gap_rs_per_qtl"], 0.02)):
                same(f"price-drop margin, {x['mandi']}", x["drop_margin_rs_per_qtl"], t.get("price_drop_margin_rs_per_qtl"))
        their_pt: dict = {}                     # several trucks may go to one mandi: match on (mandi, load)
        for x in theirs.get("per_truck") or []:
            their_pt.setdefault((x["mandi"], round(float(x["qtl"]), 4)), []).append(x)
        for t in ours.get("trucks") or []:
            queue = their_pt.get((t["mandi"], round(float(t["qtl"]), 4))) or []
            if "break_even_rs_per_qtl" in t and queue:
                p = queue.pop(0)
                same(f"break-even, {t['mandi']}", t["break_even_rs_per_qtl"], p.get("break_even_rs_per_qtl"))
                same(f"matched wins, {t['mandi']}", [t["matched_wins"], t["matched_days"]],
                     [p.get("matched_wins"), p.get("matched_days")], tol=0)
        ru, tru = ours.get("runner_up"), (theirs.get("certificate") or {}).get("runner_up")
        if ru and tru:
            same("runner-up gap", ru.get("gap_rs"), tru.get("gap_rs"))
        tr, ttr = ours.get("track_record") or {}, theirs.get("track_record") or {}
        if tr and ttr:
            same("track record (one truck) day counts",
                 [tr.get(k) for k in ("decision_days", "skipped", "stayed_home", "won", "not_ahead", "no_report")],
                 [ttr.get(k) for k in ("decision_days", "skipped", "stayed_home", "won", "not_ahead", "no_report")], tol=0)
            if tr.get("mean_gain") is not None:
                same("track record mean gain", tr["mean_gain"], ttr.get("mean_gain_all_rs_per_qtl"))
        fp, tfp = ours.get("plan_replay") or {}, (ttr.get("full_plan") or {})
        if fp and tfp:
            same("full-plan replay day counts",
                 [fp.get("won"), fp.get("not_ahead"), fp.get("stayed_home"), fp.get("no_report")],
                 [tfp.get("won_by_close_call"), tfp.get("not_ahead"), tfp.get("stayed_home"), tfp.get("no_report")], tol=0)
            same("full-plan replay total gain", fp.get("total_gain_rs"), tfp.get("total_gain_rs"))
    elif tool == "check_trip_quote":
        same("matched dates", ours.get("matched_dates"), theirs.get("matched_dates"), tol=0)
        same("room for freight per day", ours.get("rooms_rs"), theirs.get("rooms_rs"))
        for f in ("wins", "ties", "losses"):
            if ours.get(f) is not None or theirs.get(f) is not None:
                same(f, ours.get(f), theirs.get(f))
        # Each rule is feasible (with a ceiling), impossible or short of days, and so are the rules together.
        # Comparing only the ceilings that exist let a wrong combined figure through (13 Dec): both sides agreed
        # that no quote wins 4 days and that break-even is 666, and nobody compared "the highest quote that meets
        # all your rules". So every state is compared, and every ceiling, where "no figure" must match "no figure".
        mine = {r["key"]: r["state"] for r in ours.get("rules") or []}
        same("winning-days rule: state", mine.get("min_winning_days"), theirs.get("k_state"), tol=0)
        same("max_quote_for_k_rs", ours.get("max_quote_for_k_rs"), theirs.get("max_quote_for_k_rs"))
        same("break-even: state", ours.get("break_even_state"), theirs.get("break_even_state"), tol=0)
        same("break_even_quote_rs", ours.get("break_even_quote_rs"), theirs.get("break_even_quote_rs"))
        same("all rules together: state", ours.get("rules_state"), theirs.get("effective_state"), tol=0)
        same("highest quote that meets all rules", ours.get("highest_quote_rs"), theirs.get("effective_max_quote_rs"))
    return _verdict(checked, diffs)


def _verdict(checked: list, diffs: list) -> dict:
    return {"status": "disagree" if diffs else "agree", "checked": checked, "differences": diffs[:12]}
