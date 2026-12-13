"""Score a pass^k run. A run passes when the model called the expected tool with arguments that give the
expected answer, every figure in the reply is verified by the number check, and the key figure is in the reply.

    python eval/score.py [eval/results/run-....json]    (latest run if omitted; writes eval/RESULTS.md)
"""
import json, re, statistics, sys
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
DEV = str.maketrans("०१२३४५६७८९", "0123456789")
sys.stdout.reconfigure(encoding="utf-8")


def plain(s: str) -> str:
    s = s.translate(DEV)
    return re.sub(r"(?<=\d)[,\s](?=\d)", "", s)


def judge(e: dict, run: dict):
    last = run["turns"][-1]
    why = []
    calls = [c for c in last["calls"] if c["tool"] == e["tool"]]
    if not calls:
        why.append(f"tool: called {[c['tool'] for c in last['calls']] or 'nothing'}")
    elif not e.get("refusal"):
        c = calls[-1]
        ans = c["answer"]
        if ans is None:
            why.append(f"answer null: {(c['reason'] or '')[:90]}")
        else:
            for k, v in (e.get("answer") or {}).items():
                if v is None:                            # the field must be absent, e.g. no gain when home has no price
                    bad = ans.get(k) is not None
                else:
                    bad = not isinstance(ans.get(k), (int, float)) or abs(ans[k] - v) > 0.5
                if bad:
                    why.append(f"{k}={ans.get(k)}, expected {v} (args {c['args']})")
            if e.get("lines") and c.get("lines_used") != e["lines"]:
                why.append(f"lines {c.get('lines_used')}, expected {e['lines']}")
            if e.get("top") and (ans.get("items") or [{}])[0].get("group") != e["top"]:
                why.append(f"top {(ans.get('items') or [{}])[0].get('group')}, expected {e['top']}")
    if e.get("answer_null") and calls:          # the changed detail must be refused ("first": the first call;
        c = calls[0] if e["answer_null"] == "first" else calls[-1]    # the model may then widen a window, saying so)
        if c["answer"] is not None:
            why.append("the tool answered; expected a refusal")
    if last["error"]:
        why.append(f"error: {last['error'][:90]}")
    if not last["clean"]:
        why.append(f"number check: {last['flags'][:2]}")
    text = plain(last["reply"])
    for x in e.get("reply_has", []):
        if x not in text:
            why.append(f"reply lacks {x}")
    for rx in e.get("reply_re", []):
        if not re.search(rx, text, re.I):
            why.append(f"reply lacks /{rx}/")
    for rx in e.get("reply_not_re", []):                 # a claim the facts contradict, though each figure checks out
        m = re.search(rx, text, re.I | re.S)
        if m:
            why.append(f"reply claims: {m.group(0)[:90]}")
    if e.get("reply_has_any") and not any(x.lower() in text.lower() for x in e["reply_has_any"]):
        why.append(f"reply mentions none of {e['reply_has_any']}")
    return not why, why


def summary(data, items):
    by = defaultdict(list)
    for r in data["runs"]:
        by[r["id"]].append(judge(items[r["id"]]["expect"], r)[0])
    n = sum(len(v) for v in by.values())
    cost = sum(t["cost_rs"] for r in data["runs"] for t in r["turns"])
    return (sum(sum(v) for v in by.values()), n, sum(all(v) for v in by.values()), len(by), cost)


def notes() -> dict:
    """Facts about a run that its own file cannot hold (the file is never edited after the run)."""
    f = HERE / "results" / "notes.json"
    raw = json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}
    return {k: (v if isinstance(v, dict) else {"text": v}) for k, v in raw.items()}


def trace_dirs(paths):
    ds = [p.parent / p.name.replace("run-", "traces-").replace("-replay", "").replace(".json", "") for p in paths]
    return ds if all(d.is_dir() for d in ds) else []


def work_line(paths, datas) -> str:
    """Split each traced turn into model and tool work and the rest (mostly the client's request limiter)."""
    import datetime as dt
    ds = trace_dirs(paths)
    if not ds:
        return ""
    work, rest = [], []
    for f in (f for d in ds for f in d.glob("*.jsonl")):
        cur = None
        for line in f.read_text(encoding="utf-8").splitlines():
            e = json.loads(line)
            t = dt.datetime.fromisoformat(e["ts"])
            if e["event"] == "user":
                if cur:
                    work.append(cur[2]); rest.append((cur[1] - cur[0]).total_seconds() - cur[2])
                cur = [t, t, 0.0]
            elif cur:
                cur[1] = t
                if e["event"] in ("model", "tool"):
                    cur[2] += (e.get("latency_ms") or 0) / 1000
        if cur:
            work.append(cur[2]); rest.append((cur[1] - cur[0]).total_seconds() - cur[2])
    if not work:
        return ""
    work.sort(); rest.sort()
    return (f"; in a turn, model and tool work take median {work[len(work) // 2]:.1f} s and the rest, median "
            f"{rest[len(rest) // 2]:.1f} s, is mostly waiting for the client's request limiter (45 a minute) with "
            f"{' and '.join(sorted({str(d.get('concurrency') or notes().get(p.stem[4:], {}).get('concurrency', 'several')) for p, d in zip(paths, datas)}))}"
            f" conversations at once")


def combine(paths, datas) -> dict:
    """Several runs of different questions on the same code, read as one. A question in two runs is refused:
    its runs would mix two versions of the code."""
    if len(datas) == 1:
        return datas[0]
    seen = set()
    for d in datas:
        q = {r["id"] for r in d["runs"]}
        if q & seen:
            raise SystemExit(f"{sorted(q & seen)} appear in more than one of these runs")
        seen |= q
    if len({d["k"] for d in datas}) != 1:
        raise SystemExit("these runs use different k")
    pt = sum(d["stats"]["prompt_tokens"] for d in datas)
    ct = sum(d["stats"]["cached_tokens"] for d in datas)
    model = [json.loads(l).get("latency_ms") or 0 for dd in trace_dirs(paths) for f in dd.glob("*.jsonl")
             for l in f.read_text(encoding="utf-8").splitlines() if '"event": "model"' in l]
    model.sort()
    big = max(datas, key=lambda d: d["stats"]["turns"])
    ms = ({"p50": model[len(model) // 2], "p95": model[min(len(model) - 1, int(len(model) * 0.95))]} if model
          else big["stats"]["model_ms"])
    return {"k": datas[0]["k"], "runs": [r for d in datas for r in d["runs"]],
            "stats": {**big["stats"], "prompt_tokens": pt, "cached_tokens": ct, "cached_share": ct / pt if pt else 0,
                      "model_ms": ms}}


def live_lines(paths, datas, items) -> list:
    """For a replay, the live figure first: the run named in replay_of, judged as recorded, so 79 of 80 on the
    final code is never read as a live result."""
    if len(paths) != 1 or not datas[0].get("replay_of"):
        return []
    name = Path(datas[0]["replay_of"])
    src = next((c for c in (name, paths[0].parent / name.name, HERE / "results" / name.name) if c.exists()), None)
    if src is None:
        return []
    live, d = defaultdict(list), json.loads(src.read_text(encoding="utf-8"))
    for r in d["runs"]:
        live[r["id"]].append(judge(items[r["id"]]["expect"], r)[0])
    rep = defaultdict(list)
    for r in datas[0]["runs"]:
        rep[r["id"]].append(judge(items[r["id"]]["expect"], r)[0])
    n, ok = sum(len(v) for v in live.values()), sum(sum(v) for v in live.values())
    return [f"- **Live: {ok} of {n} runs passed** ({sum(all(v) and len(v) == d['k'] for v in live.values())} of "
            f"{len(live)} questions passed every run). The same recorded replies pass {sum(sum(v) for v in rep.values())} "
            f"of {sum(len(v) for v in rep.values())} on the final code, after the false alarms the live run found were "
            f"fixed (a replay, not a new model run)."]


def main():
    files = sorted((HERE / "results").glob("run-*.json"))
    paths = [Path(a) for a in sys.argv[1:]] or [files[-1]]
    datas = [json.loads(p.read_text(encoding="utf-8")) for p in paths]
    data = combine(paths, datas)
    items = {i["id"]: i for i in (json.loads(l) for l in open(HERE / "questions.jsonl", encoding="utf-8"))}
    by_item, by_lang, fails = defaultdict(list), defaultdict(list), []
    turns = [t for r in data["runs"] for t in r["turns"]]
    checks = defaultdict(int)
    for r in data["runs"]:
        ok, why = judge(items[r["id"]]["expect"], r)
        by_item[r["id"]].append(ok)
        by_lang[items[r["id"]]["lang"]].append(ok)
        for t in r["turns"]:
            for k, v in t["check_counts"].items():
                checks[k] += v
        if not ok:
            fails.append((r["id"], r["rep"], why))
    k = data["k"]
    n_runs = sum(len(v) for v in by_item.values())
    p1 = sum(sum(v) for v in by_item.values()) / n_runs
    pk = sum(all(v) and len(v) == k for v in by_item.values()) / len(by_item)
    cost = sum(t["cost_rs"] for t in turns)
    lat = sorted(t["latency_ms"] for t in turns)
    st = data["stats"]
    lines = [f"# pass^{k} on DeepSeek V4.1 Flash (Token Factory)", "",
             f"Run{'s' if len(paths) > 1 else ''} {', '.join(f'`{p.name}`' for p in paths)}: {len(by_item)} questions × {k} runs, "
             f"each in a fresh conversation, through the real chat service and MCP server."
             + (" These runs ask different questions; the run table below notes the code each ran on." if len(paths) > 1 else "")
             + "".join(f" `{p.name}` is not a new model run: it judges the replies recorded in `{d['replay_of']}` again on "
                       f"code {d['replay_commit']} (eval/replay.py re-runs every tool call; the model's words are unchanged)."
                       for p, d in zip(paths, datas) if d.get("replay_of")), "",
             *live_lines(paths, datas, items),
             f"- **pass^1 {p1:.0%}** ({sum(sum(v) for v in by_item.values())} of {n_runs} runs pass)",
             f"- **pass^{k} {pk:.0%}** ({sum(all(v) for v in by_item.values())} of {len(by_item)} questions pass every run)",
             f"- cost ₹{cost:.2f} for {len(turns)} turns (₹{cost / len(turns):.3f} a turn); prompt tokens served from cache "
             f"{st.get('cached_share') or 0:.0%}",
             f"- latency: a whole turn median {lat[len(lat) // 2] / 1000:.1f} s, slowest {lat[-1] / 1000:.1f} s; "
             f"each model call median {st['model_ms']['p50'] / 1000:.1f} s (95th percentile {st['model_ms']['p95'] / 1000:.1f} s)"
             + work_line(paths, datas),
             f"- figures in replies: {checks.get('ok', 0)} verified, {checks.get('bare', 0)} filled in from a bare id, "
             f"{checks.get('uncited', 0)} uncited but equal to a fact, "
             f"{checks.get('mismatch', 0) + checks.get('stray', 0) + checks.get('entity', 0) + checks.get('unknown', 0) + checks.get('direction', 0)} flagged", "",
             "| question | language | runs passed |", "| --- | --- | --- |"]
    for qid, v in by_item.items():
        lines.append(f"| {qid} | {items[qid]['lang']} | {sum(v)} of {len(v)} |")
    lines += ["", "By language: " + ", ".join(f"{l} {sum(v)}/{len(v)}" for l, v in sorted(by_lang.items())), ""]
    if fails:
        lines += ["## Failed runs", ""] + [f"- {q} #{rep}: " + "; ".join(w) for q, rep, w in fails]
    lines += ["", "## Every run so far (none deleted; each judged by today's scorer)", "",
              "| run | code | k | runs passed | questions passing every run | cost |", "| --- | --- | --- | --- | --- | --- |"]
    run_notes = notes()
    for fp in files:
        d = json.loads(fp.read_text(encoding="utf-8"))
        ok, n, allok, nq, c = summary(d, items)
        note = run_notes.get(fp.stem[4:], {}).get("text")
        code = d.get("commit", "before run.py recorded commits")
        if d.get("replay_of"):          # eval/replay.py: the recorded replies, judged again on later code, no model call
            code = f"{d['replay_commit']}, replaying {d['replay_of']} (no model call)"
        lines.append(f"| {fp.stem[4:]} | {code}{' (' + note + ')' if note else ''} | "
                     f"{d['k']} | {ok} of {n} | {allok} of {nq} | ₹{c:.2f} |")
    md = "\n".join(lines) + "\n"
    (HERE / "RESULTS.md").write_text(md, encoding="utf-8")
    print(md)


if __name__ == "__main__":
    main()
