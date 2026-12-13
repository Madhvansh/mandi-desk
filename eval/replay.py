"""Recorded eval replies, judged again on today's code, with no model call and no cost.

    python eval/replay.py eval/results/run-A.json [run-B.json ...]    print every reply whose findings changed
    python eval/replay.py --write eval/results/run-X.json             also save run-X-replay.json for score.py

Each recorded tool call is re-run through the same in-process MCP server the eval uses (the tools are
deterministic), and today's number check reads the recorded reply against today's tool output. The model's words
are fixed, so this answers one question: would these exact replies pass on today's code? It cannot say what the
model would have written had it seen today's output; only a live run (eval/run.py) can.
"""
import argparse, asyncio, json, subprocess, sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "src"))
sys.stdout.reconfigure(encoding="utf-8")


async def replay(paths, write):
    from mcp import Client
    from mandi_desk.server import srv
    from mandi_desk import numbers, tools
    from mandi_desk.chat import Call, add_deltas, letter
    from mandi_desk.db import store
    names = tools.name_map(store())
    git = lambda *c: subprocess.run(["git", *c], cwd=HERE.parent, capture_output=True, text=True).stdout.strip()
    commit = git("rev-parse", "--short", "HEAD") + (" (uncommitted changes)" if git("status", "--porcelain", "src") else "")
    changed_total = 0
    async with Client(srv) as client:
        for path in paths:
            data = json.loads(Path(path).read_text(encoding="utf-8"))
            changed = 0
            for run in data["runs"]:
                facts, user, n_calls, made = {}, set(), 0, []
                for t in run["turns"]:
                    user |= numbers.user_numbers(t["text"])
                    for c in t["calls"]:
                        L = letter(n_calls)
                        n_calls += 1
                        r = await client.call_tool(c["tool"], c["args"])
                        env = r.structured_content or {}
                        prev = next((x for x in reversed(made) if x.tool == c["tool"] and x.envelope.get("answer")), None)
                        if prev is not None and env.get("answer"):          # as the chat service does on a follow-up
                            add_deltas(prev, env, {})
                        made.append(Call(L, c["tool"], c["args"], {}, env, 0))
                        for f in env.get("facts") or []:
                            facts[f"{L}{f['id']}"] = f
                        user |= numbers.arg_numbers(c["args"])
                        c.update({"answer": env.get("answer"), "reason": env.get("reason"),
                                  "lines_used": env.get("lines_used")})
                    rep = numbers.check(t["reply"], facts, user, names) if not t.get("error") else numbers.Report()
                    new = {"check_counts": rep.counts(), "clean": rep.clean,
                           "flags": [(f.kind, f.message) for f in rep.findings if f.kind in numbers.FLAGS]}
                    if new["check_counts"] != t["check_counts"]:
                        changed += 1
                        bad = [(f.kind, t["reply"][f.start:f.end]) for f in rep.findings if f.kind in numbers.FLAGS]
                        print(f"{Path(path).name} {run['id']} #{run['rep']}: {t['check_counts']} -> {new['check_counts']}"
                              + (f" FLAGS {bad}" if bad else ""))
                    t.update(new)
            changed_total += changed
            print(f"{Path(path).name}: {sum(len(r['turns']) for r in data['runs'])} replies, {changed} with changed findings")
            if write:
                data["replay_of"] = Path(path).name
                data["replay_commit"] = commit
                out = Path(path).with_name(Path(path).stem + "-replay.json")
                out.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
                print("wrote", out)
    return changed_total


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("runs", nargs="+")
    ap.add_argument("--write", action="store_true")
    a = ap.parse_args()
    asyncio.run(replay(a.runs, a.write))


main()
