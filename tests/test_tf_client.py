"""The Token Factory client without the network: retries with backoff on 429, gives up on 400, stays under
the per-minute limit, and the service says plainly when the model is unreachable."""
import asyncio
import time

import httpx

from mandi_desk.chat import Bucket, Desk, TokenFactory

OK = {"choices": [{"message": {"role": "assistant", "content": "fine"}}], "usage": {"prompt_tokens": 1, "completion_tokens": 1}}


def client(statuses, **kw):
    seen = []

    def handler(req: httpx.Request):
        seen.append(req)
        code = statuses[min(len(seen) - 1, len(statuses) - 1)]
        if code == 200:
            return httpx.Response(200, json=OK)
        return httpx.Response(code, json={"error": {"message": "Rate limit exceeded", "code": "rate_limit_exceeded_error"}},
                              headers={"retry-after": "0"} if code == 429 else {})
    tf = TokenFactory("test-key", transport=httpx.MockTransport(handler), retry_base_s=0.01, rpm=6000, **kw)
    return tf, seen


def test_retries_429_then_succeeds():
    tf, seen = client([429, 429, 200])
    data = asyncio.run(tf.complete([{"role": "user", "content": "x"}], []))
    assert data["choices"][0]["message"]["content"] == "fine" and data["_retries"] == 2 and len(seen) == 3
    assert seen[0].headers["api-subscription-key"] == "test-key"


def test_does_not_retry_a_bad_request():
    tf, seen = client([400])
    try:
        asyncio.run(tf.complete([], []))
        raise AssertionError("expected failure")
    except RuntimeError as e:
        assert "HTTP 400" in str(e) and len(seen) == 1


def test_gives_up_within_the_budget():
    tf, seen = client([429], retry_budget_s=0.2)
    t0 = time.monotonic()
    try:
        asyncio.run(tf.complete([], []))
        raise AssertionError("expected failure")
    except RuntimeError as e:
        assert "429" in str(e) and time.monotonic() - t0 < 2


def test_bucket_spaces_requests():
    async def go():
        b = Bucket(rpm=600)            # 10 a second, burst of 100
        b.tokens = 0
        t0 = time.monotonic()
        for _ in range(3):
            await b.take()
        return time.monotonic() - t0
    assert 0.25 <= asyncio.run(go()) < 1.0


class DeadModel:
    model = "dead"

    async def complete(self, messages, tools):
        raise RuntimeError("HTTP 429: rate limited")


class NoTools:
    async def list_tools(self, cursor=None):
        return type("R", (), {"tools": [], "next_cursor": None})()

    async def read_resource(self, uri):
        raise RuntimeError("no resources")


def test_unreachable_model_is_said_plainly_and_not_number_checked(tmp_path, monkeypatch):
    monkeypatch.setattr("mandi_desk.chat.TRACE_DIR", tmp_path)
    d = Desk(NoTools(), DeadModel())
    asyncio.run(d.discover())
    r = asyncio.run(d.turn(None, "What did onion fetch at Lasalgaon?"))
    assert r["error"].startswith("HTTP 429") and "unreachable" in r["reply"] and r["checks"] == [] and r["clean"]


def test_a_rejected_key_says_what_to_fix(tmp_path, monkeypatch):
    """Token Factory answers a wrong key with HTTP 403 invalid_api_key_error. It is not retried, and the reply says
    which setting to fix; with no tool run, it does not point at a receipt that is not there."""
    tf, seen = client([403])
    monkeypatch.setattr("mandi_desk.chat.TRACE_DIR", tmp_path)
    d = Desk(NoTools(), tf)
    asyncio.run(d.discover())
    r = asyncio.run(d.turn(None, "What did onion fetch at Lasalgaon?"))
    assert len(seen) == 1 and "rejected the key" in r["reply"] and "SARVAM_API_KEY" in r["reply"]
    assert "receipt" not in r["reply"] and r["clean"]
