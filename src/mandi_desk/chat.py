"""The chat service: DeepSeek V4.1 Flash through Sarvam Token Factory, tools over MCP, every number checked.

The service is a plain MCP client. It knows no tool and never touches the database: tool schemas come from
tools/list, guidance from the server's instructions, mandi names from a resource. One turn: the model reads
the conversation and the discovered tools, calls tools (each result wrapped as {"call": "A", "result": ...}
so fact 3 of call A is [A3]), and writes a reply. The service then checks every figure in the reply against
the facts before the page shows it, and writes a trace a stranger could follow.
"""
from __future__ import annotations

import asyncio
import datetime as dt
import json
import os
import random
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

import httpx

from . import numbers

ROOT = Path(__file__).resolve().parents[2]
TF_URL = os.environ.get("TF_URL", "https://api.sarvam.ai/v2/chat/completions")
MODEL = os.environ.get("TF_MODEL", "deepseekv4.1-flash-1017")
PRICE = {"deepseekv4.1-flash-1017": (14.0, 0.25, 55.0), "deepseekv4.1-flash-1017-interactive": (25.0, 0.5, 105.0)}
MAX_ROUNDS = 5
TRACE_DIR = Path(os.environ.get("MANDI_TRACES", ROOT / "traces"))

PERSONA = """You are Mandi desk, the assistant of the market manager of a farmer producer organisation (FPO) near Lasalgaon, Nashik, Maharashtra. Every evening the manager decides where tomorrow's produce goes: the home mandi or another yard in reach.

How to answer:
- Get every number from a tool. Each tool result is wrapped as {"call": "A", "result": ...}; its facts have ids, so fact 3 of call A is [A3].
- Write each figure followed by its fact id, like ₹2,306/qtl [A2]. Write only figures that are facts; if a figure you want is not a fact, leave it out.
- Answer in the language of the question (English, Hindi or Marathi, in its script), in 2 to 4 short sentences. Keep mandi names as the tools give them."""


def say(line: str) -> None:
    """One line on the service's own terminal (`docker compose logs chat`). Never the key, never a payload."""
    try:
        print(line, flush=True)
    except UnicodeEncodeError:                     # a console that cannot print ₹ or Devanagari must not fail the turn
        print(line.encode("ascii", "backslashreplace").decode("ascii"), flush=True)
    except Exception:
        pass


def clip(text: str, n: int) -> str:
    text = " ".join(str(text).split())
    return text if len(text) <= n else text[: n - 1] + "…"


def result_line(env: dict, view: dict, is_error: bool) -> str:
    """What a tool sent back, in one line: how many facts, from which CSV lines. Reads only the generic result
    shape (facts with their lines), so it holds for any tool the server offers."""
    if is_error or (not env and view.get("error")):
        return "error: " + clip(view.get("error", "the tool failed"), 160)
    facts = env.get("facts") or []
    used = env.get("lines_used") or sorted({ln for f in facts for ln in (f.get("lines") or [])})
    direct = sorted({ln for f in facts if 0 < len(f.get("lines") or []) <= 3 for ln in f["lines"]})
    parts = [f"{len(facts)} fact{'' if len(facts) == 1 else 's'}"]
    if used:
        parts.append(f"from {len(used)} CSV line{'' if len(used) == 1 else 's'}"
                     + (f" ({used[0]} to {used[-1]})" if len(used) > 1 else f" ({used[0]})"))
    if direct and len(used) > len(direct):
        parts.append("figures read straight from lines " + ", ".join(str(x) for x in direct[:12])
                     + (" …" if len(direct) > 12 else ""))
    head = "no answer: " + clip(env.get("reason") or "", 140) + "; " if env.get("answer") is None and env.get("reason") else ""
    return head + " ".join(parts)


def system_prompt(server_instructions: str | None) -> str:
    """Byte-stable for the whole session, so Token Factory can serve it from its prompt cache."""
    if not server_instructions:
        return PERSONA
    return PERSONA + "\n\nFrom the data server:\n" + server_instructions.strip()


@dataclass
class Call:
    letter: str
    tool: str
    args: dict
    view: dict
    envelope: dict
    latency_ms: int
    diff: str = ""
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


def describe_diff(new: dict, old: Optional[dict]) -> str:
    if old is None:
        return ""
    keys = sorted(set(new) | set(old))
    ch = [f"{k.replace('_', ' ')} {old.get(k, 'default')} → {new.get(k, 'default')}" for k in keys
          if new.get(k) != old.get(k)]
    return ("Changed: " + "; ".join(ch)) if ch else "Same question as before"


def add_deltas(prev: Call, env: dict, view: dict) -> None:
    """A follow-up that changes one detail gets facts for what changed in the result, so the model never
    subtracts. Which numbers to compare is declared by the server (env["headline"])."""
    a0, a1 = prev.envelope.get("answer") or {}, env.get("answer") or {}
    n = len(env.get("facts", []))
    for key, label, unit in env.get("headline") or []:
        if isinstance(a0.get(key), (int, float)) and isinstance(a1.get(key), (int, float)):
            n += 1
            f = {"id": str(n), "label": f"Change in {label} since call {prev.letter} ({a0[key]} -> {a1[key]})",
                 "value": round(a1[key] - a0[key], 2), "unit": unit, "entity": "plan"}
            env.setdefault("facts", []).append(f)
            view.setdefault("facts", []).append({k: f[k] for k in ("id", "label", "value", "unit")})


class Bucket:
    """Client-side token bucket, so the service itself stays under the account's requests-per-minute limit
    (Token Factory enforces 50 a minute per account on pay-as-you-go, replenished continuously)."""

    def __init__(self, rpm: float):
        self.rate = rpm / 60.0
        self.capacity = max(1.0, rpm / 6.0)          # a burst of about ten seconds' worth
        self.tokens = self.capacity
        self.t = time.monotonic()
        self.lock = asyncio.Lock()

    async def take(self) -> None:
        async with self.lock:
            while True:
                now = time.monotonic()
                self.tokens = min(self.capacity, self.tokens + (now - self.t) * self.rate)
                self.t = now
                if self.tokens >= 1:
                    self.tokens -= 1
                    return
                await asyncio.sleep((1 - self.tokens) / self.rate)


RETRY = (429, 500, 502, 503, 504)


class TokenFactory:
    def __init__(self, key: str, model: str = MODEL, transport=None, retry_base_s: float = 1.0,
                 retry_budget_s: float | None = None, rpm: float | None = None):
        self.key, self.model = key, model
        self.http = httpx.AsyncClient(timeout=httpx.Timeout(60.0, connect=10.0), transport=transport)
        self.retry_base_s = retry_base_s
        self.retry_budget_s = retry_budget_s if retry_budget_s is not None else float(os.environ.get("TF_RETRY_BUDGET_S", "45"))
        self.bucket = Bucket(rpm or float(os.environ.get("TF_RPM", "45")))
        self.retries = 0

    async def complete(self, messages: list, tools: list) -> dict:
        body = {"model": self.model, "messages": messages, "tools": tools, "parallel_tool_calls": False,
                "reasoning_effort": os.environ.get("REASONING_EFFORT", "low"),
                "max_tokens": int(os.environ.get("MAX_TOKENS", "4000"))}
        last, delay = None, self.retry_base_s
        deadline = time.monotonic() + self.retry_budget_s
        for attempt in range(10):
            await self.bucket.take()
            t0 = time.perf_counter()
            try:
                r = await self.http.post(TF_URL, headers={"api-subscription-key": self.key}, json=body)
            except httpx.HTTPError as e:
                last = f"network error: {type(e).__name__}"
            else:
                if r.status_code == 200:
                    data = r.json()
                    data["_latency_ms"] = int((time.perf_counter() - t0) * 1000)
                    data["_retries"] = attempt
                    return data
                last = f"HTTP {r.status_code}: {r.text[:200]}"
                if r.status_code in (401, 403):        # say what to fix, not the raw body
                    last = f"Token Factory rejected the key (HTTP {r.status_code}); check SARVAM_API_KEY in .env: {r.text[:200]}"
                if r.status_code not in RETRY:
                    break
                try:                                   # honour Retry-After when the server sends one
                    delay = max(delay, float(r.headers.get("retry-after", "")))
                except ValueError:
                    pass
            wait = delay * (0.5 + random.random())     # jitter, so parallel conversations do not retry in step
            if time.monotonic() + wait > deadline:
                break
            self.retries += 1
            await asyncio.sleep(wait)
            delay = min(delay * 2, 16.0)
        raise RuntimeError(last or "model call failed")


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
        self.names: dict = {}
        self.system = PERSONA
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
        self.system = system_prompt(getattr(self.mcp, "instructions", None))
        try:                                       # optional: the server's name list sharpens the entity check
            res = await self.mcp.read_resource("mandi://dataset/names")
            self.names = json.loads(res.contents[0].text)
        except Exception:
            self.names = {}

    async def read_rows(self, lines: list[int]) -> str:
        res = await self.mcp.read_resource("mandi://rows/" + ",".join(str(x) for x in sorted(set(lines))))
        return res.contents[0].text

    def conversation(self, cid: Optional[str]) -> Conversation:
        if cid and cid in self.convs:
            return self.convs[cid]
        c = Conversation(id=cid if (cid and cid.isalnum()) else uuid.uuid4().hex[:12])
        c.messages = [{"role": "system", "content": self.system}]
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
        prev_call = next((x for x in reversed(c.calls) if x.tool == name and x.envelope.get("answer")), None)
        if prev_call is not None and env.get("answer"):
            add_deltas(prev_call, env, view)
        call = Call(L, name, args, view, env, ms, describe_diff(args, prev_call.args if prev_call else None),
                    is_error=is_error)
        for f in env.get("facts", []) or []:
            c.facts[f"{L}{f['id']}"] = f
        c.user_nums |= numbers.arg_numbers(args)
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
        say(f"[{c.id}] question: {clip(text, 200)}")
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
                say(f"[{c.id}] tool call {letter(c.n_calls)}: {fn.get('name', '')} "
                    f"{clip(json.dumps(args, ensure_ascii=False), 400)}")
                call = await self.call_tool(c, fn.get("name", ""), args)
                new_calls.append(call)
                say(f"[{c.id}] tool result {call.letter}: {result_line(call.envelope, call.view, call.is_error)}"
                    f" [{call.latency_ms} ms]")
                self.trace(c, {"event": "tool", "call": call.letter, "tool": call.tool, "args": call.args,
                               "latency_ms": call.latency_ms, "diff": call.diff, "view": call.view,
                               "agreement": call.envelope.get("agreement")})
                c.messages.append({"role": "tool", "tool_call_id": tc.get("id", ""),
                                   "content": json.dumps({"call": call.letter, "result": call.view}, ensure_ascii=False)})
        else:
            reply = reply or "I could not finish within the tool budget; please ask a narrower question."
        service_msg = bool(err and not reply)
        if service_msg:
            reply = ("The language model is unreachable right now: " + err.split(":")[0] + "."
                     + (" The data tools still work: the receipt below shows what was computed before the failure."
                        if new_calls else ""))
        # the number check is for the model's words; the service's own message is not checked against facts
        rep = numbers.Report() if service_msg else numbers.check(reply, c.facts, c.user_nums, self.names)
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
                       "envelope": x.envelope, "is_error": x.is_error} for x in new_calls],
            "facts": dict(c.facts),
            "usage": usage_sum, "cost_rs": round(spent, 4), "latency_ms": int((time.perf_counter() - t_start) * 1000),
            "model": getattr(self.model, "model", MODEL),
        }
        self.trace(c, {"event": "reply", "reply": reply, "checks": counts, "usage": usage_sum, "cost_rs": spent})
        flagged = sum(counts.get(k, 0) for k in ("mismatch", "stray", "entity", "unknown", "direction"))
        say(f"[{c.id}] reply: " + (f"model error: {clip(err, 160)}" if service_msg else
                                   f"{counts.get('ok', 0)} figures checked against the facts, {flagged} flagged")
            + f" [{out['latency_ms']} ms, Rs {spent:.3f}]")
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
                "checks": s["checks"], "model": getattr(self.model, "model", MODEL),
                "speech_cost_rs": round(s.get("speech_cost_rs", 0), 4)}
