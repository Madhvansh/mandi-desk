"""The chat loop: DeepSeek V4.1 Flash through Sarvam Token Factory, tools over MCP, every number checked.

One turn: the model reads the conversation and the tools the MCP server lists, calls tools
(each result wrapped as {"call": "A", "result": ...} so fact 3 of call A is [A3]), and writes a
reply. The service then checks every figure in the reply against the facts before the page
shows it, and writes a trace a stranger could follow.
"""
from __future__ import annotations

import asyncio
import datetime as dt
import json
import os
import re
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional

import httpx

from . import numbers
from .db import ROOT, store

TF_URL = os.environ.get("TF_URL", "https://api.sarvam.ai/v2/chat/completions")
MODEL = os.environ.get("TF_MODEL", "deepseekv4.1-flash-1017")
PRICE = {"deepseekv4.1-flash-1017": (14.0, 0.25, 55.0), "deepseekv4.1-flash-1017-interactive": (25.0, 0.5, 105.0)}
MAX_ROUNDS = 5
TRACE_DIR = Path(os.environ.get("MANDI_TRACES", ROOT / "traces"))

SYSTEM_PROMPT = """You are Mandi desk, the assistant of the market manager of a farmer producer organisation (FPO) near Lasalgaon, Nashik, Maharashtra. Every evening the manager decides where tomorrow's onion, tomato or potato goes: the home mandi or another yard in reach.

Data: Agmarknet daily prices for Maharashtra onion, tomato and potato, 1 Jun to 11 Dec 2026, in rupees per quintal (100 kg). "Today" means 11 Dec 2026, the last date in the data; "tomorrow" means the next trading day.

How to answer:
- Get every number from a tool. Each tool result is wrapped as {"call": "A", "result": ...}; its facts have ids, so fact 3 of call A is [A3].
- Write each figure followed by its fact id, like ₹2,306/qtl [A2]. Write only figures that are facts; if a figure you want is not a fact, leave it out.
- Answer in the language of the question (English, Hindi or Marathi, in its script), in 2 to 4 short sentences. Keep mandi names as the tools give them.
- For "where should my trucks go", use plan_trucks. Pass the manager's rules as arguments (for example "at most one truck per mandi" is max_trucks_per_mandi=1). Mention the track record honestly when the tool gives one.
- For a transporter's quote, use check_trip_quote: a price for the whole trip is trip_cost_rs, a price per quintal is trip_cost_rs_per_qtl. Never convert a per-km rate yourself.
- Call dataset_info before saying the data cannot answer something. Never forecast prices.
- If a tool returns answer null, explain its reason in plain words and suggest what the manager can ask instead."""


@dataclass
class Call:
    letter: str
    tool: str
    args: dict
    view: dict
    envelope: dict
    latency_ms: int
    diff: str = ""
    agreement: dict = field(default_factory=dict)
    is_error: bool = False


@dataclass
class Conversation:
    id: str
    messages: list = field(default_factory=list)       # OpenAI-style history sent to the model
    facts: dict = field(default_factory=dict)           # "A3" -> fact
    calls: list = field(default_factory=list)
    n_calls: int = 0
    user_nums: set = field(default_factory=set)


def letter(n: int) -> str:
    s = ""
    n += 1
    while n:
        n, r = divmod(n - 1, 26)
        s = chr(65 + r) + s
    return s


def mcp_tools_to_openai(tools) -> list[dict]:
    return [{"type": "function", "function": {"name": t.name, "description": t.description or "",
                                              "parameters": t.input_schema}} for t in tools]


def describe_diff(tool: str, new: dict, old: Optional[dict]) -> str:
    if old is None:
        return ""
    keys = sorted(set(new) | set(old))
    ch = [f"{k.replace('_', ' ')} {old.get(k, 'default')} → {new.get(k, 'default')}" for k in keys
          if new.get(k) != old.get(k)]
    return ("Changed: " + "; ".join(ch)) if ch else "Same question as before"


def mandi_names() -> dict:
    s = store()
    names = {}
    for m in s.mandis:
        names[m.casefold()] = m
        base = re.sub(r"\s*\(.*\)$", "", m).strip().casefold()
        if base and base not in names:
            names[base] = m
    for mk, m in s.markets.items():
        names.setdefault(mk.casefold(), m)
    for a, c in s.aliases.get("market", {}).items():
        target = c if c in s.mandis else s.markets.get(c, c)
        names.setdefault(a, target)
    return names


class TokenFactory:
    def __init__(self, key: str, model: str = MODEL):
        self.key, self.model = key, model
        self.http = httpx.AsyncClient(timeout=httpx.Timeout(60.0, connect=10.0))

    async def complete(self, messages: list, tools: list) -> dict:
        body = {"model": self.model, "messages": messages, "tools": tools, "parallel_tool_calls": False,
                "reasoning_effort": os.environ.get("REASONING_EFFORT", "low"),
                "max_tokens": int(os.environ.get("MAX_TOKENS", "4000"))}
        last = None
        for attempt in range(3):
            t0 = time.perf_counter()
            try:
                r = await self.http.post(TF_URL, headers={"api-subscription-key": self.key}, json=body)
            except httpx.HTTPError as e:
                last = f"network error: {type(e).__name__}"
                await asyncio.sleep(1.5 * (attempt + 1))
                continue
            ms = int((time.perf_counter() - t0) * 1000)
            if r.status_code == 200:
                data = r.json()
                data["_latency_ms"] = ms
                return data
            last = f"HTTP {r.status_code}: {r.text[:200]}"
            if r.status_code not in (429, 500, 502, 503, 504):
                break
            await asyncio.sleep(1.5 * (attempt + 1))
        raise RuntimeError(last or "model call failed")


class FakeModel:
    """Deterministic stand-in for tests and for running without a key. It is not the product."""
    model = "fake"

    async def complete(self, messages: list, tools: list) -> dict:
        last = messages[-1]
        if last["role"] == "tool":
            res = json.loads(last["content"])
            call, view = res["call"], res["result"]
            if view.get("answer") is None:
                text = "The data cannot answer that as asked: " + view.get("reason", "")
            else:
                nums = [f for f in view["facts"] if isinstance(f["value"], (int, float))][:3]
                text = "; ".join(f"{f['label']}: {numbers.fmt_value(f)} [{call}{f['id']}]" for f in nums) + "."
            return {"choices": [{"message": {"role": "assistant", "content": text}}],
                    "usage": {"prompt_tokens": 0, "completion_tokens": 0}, "_latency_ms": 0}
        q = last["content"]
        ql = q.casefold()
        nums = [float(x.replace(",", "")) for x in re.findall(r"\d[\d,]*(?:\.\d+)?", q)]
        if any(w in ql for w in ("quote", "driver", "transporter", "trip")):
            name, args = "check_trip_quote", {"commodity": "Onion", "origin": "Vinchur", "destination": "Lasalgaon",
                                               "quantity_qtl": 20, "trip_cost_rs": nums[0] if nums else 1400,
                                               "date_from": "2026-12-05", "date_to": "2026-12-11"}
        elif any(w in ql for w in ("truck", "plan", "where should", "ट्रक", "गाडी")):
            name, args = "plan_trucks", {"commodity": "Onion", "origin": "Lasalgaon",
                                         "quantity_qtl": next((n for n in nums if n >= 20), 160), "variety": "Red"}
            if "one" in ql or "1 per" in ql or "एक" in ql:
                args["max_trucks_per_mandi"] = 1
            cap = re.search(r"(\d+)\s*(?:qtl|quintal)s?\s*(?:truck|trucks)", ql)
            if cap:
                args["truck_capacity_qtl"] = float(cap.group(1))
        elif "arriv" in ql or "how much came" in ql:
            name, args = "dataset_info", {}
        elif any(w in ql for w in ("compare", "most", "highest", "best price")):
            name, args = "compare_prices", {"commodity": "Tomato" if "tomato" in ql else "Onion",
                                            "date_from": "2026-11-01", "date_to": "2026-11-30", "limit": 5}
        else:
            name, args = "get_prices", {"commodity": "Onion", "market": "Lasalgaon", "date": "2026-12-10", "variety": "Red"}
        tc = {"id": f"call_{uuid.uuid4().hex[:8]}", "type": "function",
              "function": {"name": name, "arguments": json.dumps(args)}}
        return {"choices": [{"message": {"role": "assistant", "content": "Checking the data.", "tool_calls": [tc]}}],
                "usage": {"prompt_tokens": 0, "completion_tokens": 0}, "_latency_ms": 0}


def cost_rs(model: str, usage: dict) -> float:
    pin, pc, pout = PRICE.get(model, PRICE[MODEL])
    cached = (usage.get("prompt_tokens_details") or {}).get("cached_tokens", 0) or 0
    return ((usage.get("prompt_tokens", 0) - cached) * pin + cached * pc + usage.get("completion_tokens", 0) * pout) / 1e6


class Desk:
    """Holds the MCP client, the model and the conversations."""

    def __init__(self, mcp_client, model):
        self.mcp = mcp_client
        self.model = model
        self.convs: dict[str, Conversation] = {}
        self.tools: list = []
        self.tool_names: set = set()
        self.names = mandi_names()
        self.stats = {"turns": 0, "errors": 0, "cost_rs": 0.0, "prompt_tokens": 0, "cached_tokens": 0,
                      "completion_tokens": 0, "tool_calls": {}, "tool_ms": {}, "model_ms": [], "checks": {}}
        TRACE_DIR.mkdir(parents=True, exist_ok=True)

    async def discover(self):
        tools, cursor = [], None
        while True:
            res = await self.mcp.list_tools(cursor=cursor) if cursor else await self.mcp.list_tools()
            tools += res.tools
            cursor = getattr(res, "next_cursor", None)
            if not cursor:
                break
        self.tools = mcp_tools_to_openai(tools)
        self.tool_names = {t["function"]["name"] for t in self.tools}

    def conversation(self, cid: Optional[str]) -> Conversation:
        if cid and cid in self.convs:
            return self.convs[cid]
        c = Conversation(id=cid or uuid.uuid4().hex[:12])
        c.messages = [{"role": "system", "content": SYSTEM_PROMPT}]
        self.convs[c.id] = c
        return c

    def trace(self, c: Conversation, event: dict):
        event["ts"] = dt.datetime.now(dt.timezone.utc).isoformat()
        with open(TRACE_DIR / f"{c.id}.jsonl", "a", encoding="utf-8") as f:
            f.write(json.dumps(event, ensure_ascii=False, default=str) + "\n")

    async def call_tool(self, c: Conversation, name: str, args: dict) -> Call:
        L = letter(c.n_calls)
        c.n_calls += 1
        t0 = time.perf_counter()
        is_error = False
        if name not in self.tool_names:
            view, env, is_error = {"error": f"no tool called {name}"}, {}, True
        else:
            try:
                r = await self.mcp.call_tool(name, args)
                is_error = bool(getattr(r, "is_error", False))
                text = r.content[0].text if r.content else "{}"
                try:
                    view = json.loads(text)
                except json.JSONDecodeError:
                    view = {"error": text}
                env = r.structured_content or {}
            except Exception as e:                     # a tool failure is reported to the model, not raised
                view, env, is_error = {"error": f"{type(e).__name__}: {e}"}, {}, True
        ms = int((time.perf_counter() - t0) * 1000)
        prev_call = next((x for x in reversed(c.calls) if x.tool == name), None)
        prev = prev_call.args if prev_call else None
        if prev_call is not None and env.get("answer") and prev_call.envelope.get("answer"):
            add_deltas(name, prev_call, env, view)
        call = Call(L, name, args, view, env, ms, describe_diff(name, args, prev), is_error=is_error)
        for f in env.get("facts", []) or []:
            c.facts[f"{L}{f['id']}"] = f
        call.agreement = agreement(name, args, env)
        c.calls.append(call)
        self.stats["tool_calls"][name] = self.stats["tool_calls"].get(name, 0) + 1
        self.stats["tool_ms"].setdefault(name, []).append(ms)
        return call

    async def turn(self, cid: Optional[str], text: str) -> dict:
        c = self.conversation(cid)
        t_start = time.perf_counter()
        c.messages.append({"role": "user", "content": text})
        c.user_nums |= numbers.user_numbers(text)
        self.trace(c, {"event": "user", "text": text})
        status, new_calls = [], []
        usage_sum = {"prompt_tokens": 0, "cached_tokens": 0, "completion_tokens": 0, "reasoning_tokens": 0}
        spent, reply, err = 0.0, "", None
        for _ in range(MAX_ROUNDS):
            try:
                data = await self.model.complete(c.messages, self.tools)
            except Exception as e:
                err = str(e)
                self.stats["errors"] += 1
                break
            msg = data["choices"][0]["message"]
            u = data.get("usage") or {}
            cached = (u.get("prompt_tokens_details") or {}).get("cached_tokens", 0) or 0
            usage_sum["prompt_tokens"] += u.get("prompt_tokens", 0)
            usage_sum["cached_tokens"] += cached
            usage_sum["completion_tokens"] += u.get("completion_tokens", 0)
            usage_sum["reasoning_tokens"] += (u.get("completion_tokens_details") or {}).get("reasoning_tokens", 0) or 0
            spent += cost_rs(getattr(self.model, "model", MODEL), u)
            self.stats["model_ms"].append(data.get("_latency_ms", 0))
            self.trace(c, {"event": "model", "latency_ms": data.get("_latency_ms"), "usage": u,
                           "content": msg.get("content"), "tool_calls": msg.get("tool_calls")})
            am = {"role": "assistant", "content": msg.get("content") or ""}
            if msg.get("reasoning_content"):
                am["reasoning_content"] = msg["reasoning_content"]
            tcs = msg.get("tool_calls") or []
            if not tcs:
                reply = msg.get("content") or ""
                c.messages.append(am)
                break
            am["tool_calls"] = tcs
            c.messages.append(am)
            if msg.get("content"):
                status.append(msg["content"])
            for tc in tcs:
                fn = tc.get("function", {})
                try:
                    args = json.loads(fn.get("arguments") or "{}")
                except json.JSONDecodeError:
                    args = {}
                call = await self.call_tool(c, fn.get("name", ""), args)
                new_calls.append(call)
                self.trace(c, {"event": "tool", "call": call.letter, "tool": call.tool, "args": call.args,
                               "latency_ms": call.latency_ms, "diff": call.diff, "view": call.view,
                               "agreement": call.agreement})
                c.messages.append({"role": "tool", "tool_call_id": tc.get("id", ""),
                                   "content": json.dumps({"call": call.letter, "result": call.view}, ensure_ascii=False)})
        else:
            reply = reply or "I could not finish within the tool budget; please ask a narrower question."
        if err and not reply:
            reply = ("The language model is unreachable right now (" + err.split(":")[0] + "). The data tools still "
                     "work: the receipt below shows what was computed before the failure.")
        rep = numbers.check(reply, c.facts, c.user_nums, self.names)
        counts = rep.counts()
        for k, v in counts.items():
            self.stats["checks"][k] = self.stats["checks"].get(k, 0) + v
        self.stats["turns"] += 1
        self.stats["cost_rs"] += spent
        for k in ("prompt_tokens", "cached_tokens", "completion_tokens"):
            self.stats[k] += usage_sum[k]
        out = {
            "conversation_id": c.id, "reply": reply, "error": err,
            "checks": [f.__dict__ for f in rep.findings], "check_counts": counts, "clean": rep.clean,
            "status": status,
            "calls": [{"letter": x.letter, "tool": x.tool, "args": x.args, "diff": x.diff, "latency_ms": x.latency_ms,
                       "envelope": x.envelope, "agreement": x.agreement, "is_error": x.is_error} for x in new_calls],
            "facts": {k: v for k, v in c.facts.items()},
            "usage": usage_sum, "cost_rs": round(spent, 4), "latency_ms": int((time.perf_counter() - t_start) * 1000),
            "model": getattr(self.model, "model", MODEL),
        }
        self.trace(c, {"event": "reply", "reply": reply, "checks": counts, "usage": usage_sum, "cost_rs": spent})
        return out

    def stats_view(self) -> dict:
        def pct(xs, p):
            xs = sorted(xs)
            return xs[min(len(xs) - 1, int(round(p * (len(xs) - 1))))] if xs else None
        s = self.stats
        return {"turns": s["turns"], "errors": s["errors"], "cost_rs": round(s["cost_rs"], 4),
                "prompt_tokens": s["prompt_tokens"], "cached_tokens": s["cached_tokens"],
                "cached_share": round(s["cached_tokens"] / s["prompt_tokens"], 3) if s["prompt_tokens"] else None,
                "completion_tokens": s["completion_tokens"],
                "model_ms": {"p50": pct(s["model_ms"], .5), "p95": pct(s["model_ms"], .95)},
                "tools": {k: {"calls": v, "p50_ms": pct(s["tool_ms"][k], .5), "p95_ms": pct(s["tool_ms"][k], .95)}
                          for k, v in s["tool_calls"].items()},
                "checks": s["checks"], "model": getattr(self.model, "model", MODEL)}


DELTA_KEYS = {"plan_trucks": [("plan_total_rs", "plan total", "rs"), ("gain_rs", "gain over selling at home", "rs")],
              "check_trip_quote": [("wins", "days the trip wins", "days"), ("break_even_quote_rs", "break-even quote", "rs")]}


def add_deltas(tool: str, prev: "Call", env: dict, view: dict) -> None:
    """A follow-up that changes one detail gets facts for what changed in the result, so the model never subtracts."""
    a0, a1 = prev.envelope["answer"], env["answer"]
    n = len(env.get("facts", []))
    for key, label, unit in DELTA_KEYS.get(tool, []):
        if isinstance(a0.get(key), (int, float)) and isinstance(a1.get(key), (int, float)):
            n += 1
            f = {"id": str(n), "label": f"Change in {label} since call {prev.letter} ({a0[key]} -> {a1[key]})",
                 "value": round(a1[key] - a0[key], 2), "unit": unit, "entity": "plan"}
            env.setdefault("facts", []).append(f)
            view.setdefault("facts", []).append({k: f[k] for k in ("id", "label", "value", "unit")})


def agreement(tool: str, args: dict, env: dict) -> dict:
    """N-version check (SPEC §19.1): recompute with the independent checker, if it is installed."""
    try:
        from .agree import compare
    except Exception:
        return {"status": "unavailable"}
    try:
        return compare(tool, args, env)
    except Exception as e:
        return {"status": "error", "detail": f"{type(e).__name__}: {e}"[:200]}
