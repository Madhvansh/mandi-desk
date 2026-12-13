"""pass^k on the real model: every question k times, each in a fresh conversation, through the real chat
service code and the MCP server. Needs SARVAM_API_KEY. Writes eval/results/run-<time>.json; score.py reads it.

    python eval/run.py --k 4 [--only q1-en,q2-hi] [--concurrency 2]
"""
import argparse, asyncio, datetime as dt, json, os, sys, time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "src"))
sys.stdout.reconfigure(encoding="utf-8")


async def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--k", type=int, default=4)
    ap.add_argument("--only", default="")
    ap.add_argument("--concurrency", type=int, default=2)
    a = ap.parse_args()
    stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    import subprocess
    git = lambda *c: subprocess.run(["git", *c], cwd=HERE.parent, capture_output=True, text=True).stdout.strip()
    commit = git("rev-parse", "--short", "HEAD") + (" (uncommitted changes)" if git("status", "--porcelain", "src") else "")
    os.environ["MANDI_TRACES"] = str(HERE / "results" / f"traces-{stamp}")
    from mcp import Client
    from mandi_desk.chat import Desk, TokenFactory
    from mandi_desk.server import srv
    from mandi_desk import numbers
    items = [json.loads(l) for l in open(HERE / "questions.jsonl", encoding="utf-8")]
    if a.only:
        items = [i for i in items if i["id"] in a.only.split(",")]
    sem = asyncio.Semaphore(a.concurrency)
    out = []
    async with Client(srv) as client:
        desk = Desk(client, TokenFactory(os.environ["SARVAM_API_KEY"]))
        await desk.discover()

        async def one(item, rep):
            async with sem:
                cid, turns = None, []
                for text in item["turns"]:
                    t0 = time.perf_counter()
                    r = await desk.turn(cid, text)
                    cid = r["conversation_id"]
                    turns.append({"text": text, "reply": r["reply"], "error": r["error"], "clean": r["clean"],
                                  "check_counts": r["check_counts"],
                                  "flags": [(f["kind"], f["message"]) for f in r["checks"]
                                            if f["kind"] in numbers.FLAGS],
                                  "calls": [{"tool": c["tool"], "args": c["args"], "answer": c["envelope"].get("answer"),
                                             "lines_used": c["envelope"].get("lines_used"),
                                             "reason": c["envelope"].get("reason")} for c in r["calls"]],
                                  "usage": r["usage"], "cost_rs": r["cost_rs"],
                                  "latency_ms": int((time.perf_counter() - t0) * 1000)})
                out.append({"id": item["id"], "rep": rep, "conversation_id": cid, "turns": turns})
                print(f"{item['id']} #{rep}: {[c['tool'] for t in turns for c in t['calls']]} clean={turns[-1]['clean']} Rs{sum(t['cost_rs'] for t in turns):.3f}", flush=True)

        await asyncio.gather(*(one(i, r) for i in items for r in range(a.k)))
        stats = desk.stats_view()
    path = HERE / "results" / f"run-{stamp}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"k": a.k, "stamp": stamp, "commit": commit, "concurrency": a.concurrency, "stats": stats, "runs": out},
                               ensure_ascii=False, indent=1), encoding="utf-8")
    print("wrote", path, "| cost Rs", stats["cost_rs"])


asyncio.run(main())
