"""End to end: a model that words a loss as a gain is caught before the reply is shown (no key, no network)."""
import json

import pytest
from fastapi.testclient import TestClient
from mcp import Client

import mandi_desk.app as appmod
from fake_model import FakeModel


class WrongWay(FakeModel):
    """Plays a model that cites the right fact with the right figure, but says the rule made money."""
    async def complete(self, messages: list, tools: list) -> dict:
        last = messages[-1]
        if last["role"] == "tool":
            res = json.loads(last["content"])
            neg = next(f for f in res["result"]["facts"] if isinstance(f["value"], (int, float)) and f["value"] < 0)
            text = f"Good news: on average the rule made ₹{abs(neg['value'])} more than selling at home [{res['call']}{neg['id']}]."
            return {"choices": [{"message": {"role": "assistant", "content": text}}],
                    "usage": {"prompt_tokens": 0, "completion_tokens": 0}, "_latency_ms": 0}
        return await super().complete(messages, tools)


@pytest.fixture(scope="module")
def client(tmp_path_factory, monkeypatch_module):
    from mandi_desk.server import srv
    monkeypatch_module.setattr("mandi_desk.chat.TRACE_DIR", tmp_path_factory.mktemp("traces"))
    monkeypatch_module.setattr(appmod, "MCP_FACTORY", lambda: Client(srv))
    monkeypatch_module.setattr(appmod, "MODEL_FACTORY", WrongWay)
    with TestClient(appmod.app) as c:
        yield c


def test_a_loss_called_a_gain_is_flagged_in_the_reply(client):
    q = ("I have 160 quintals of red onion at Lasalgaon and our trucks carry 70 quintals. At most one truck per mandi. "
         "Where should each truck go?")
    d = client.post("/api/chat", json={"message": q}).json()
    assert d["check_counts"].get("direction") == 1 and d["clean"] is False
    flag = next(c for c in d["checks"] if c["kind"] == "direction")
    assert "a loss" in flag["message"] and flag["value"] < 0
