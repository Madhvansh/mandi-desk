"""Voice without the network: what is sent to Saaras and Bulbul, what is read aloud, and the endpoints."""
import asyncio
import base64
import io
import json

import httpx
import pytest
from fastapi.testclient import TestClient
from mcp import Client

import mandi_desk.app as appmod
from fake_model import FakeModel
from mandi_desk.speech import Speech, guess_language, speakable, tts_cost_rs


def test_speakable_drops_fact_ids_and_markdown():
    r = "**Plan:** send 70 qtl to Nashik (₹2,300/qtl [A12]) and keep 20 qtl [A28].\n- Gain ₹16,084 [A32][A33]."
    assert speakable(r) == "Plan: send 70 qtl to Nashik (₹2,300/qtl) and keep 20 qtl. Gain ₹16,084."


def test_language_guess():
    assert guess_language("Where should the trucks go?") == "en-IN"
    assert guess_language("ट्रक कहाँ भेजें, और कितना ज़्यादा मिलेगा?") == "hi-IN"
    assert guess_language("प्रत्येक गाडी कुठे पाठवू, आणि किती जास्त मिळेल?") == "mr-IN"


def test_cost_is_per_thousand_characters():
    assert tts_cost_rs("x" * 500) == 1.0


def test_requests_sent_to_sarvam():
    seen = []

    def handler(req: httpx.Request):
        seen.append(req)
        if req.url.path == "/speech-to-text":
            return httpx.Response(200, json={"transcript": "लासलगाव में प्याज़ का भाव", "language_code": "hi-IN",
                                             "request_id": "r1"})
        return httpx.Response(200, json={"audios": [base64.b64encode(b"ID3fake").decode()], "request_id": "r2"})

    sp = Speech("k", transport=httpx.MockTransport(handler))
    out = asyncio.run(sp.transcribe(b"webm-bytes", "q.webm", "audio/webm", ["Lasalgaon", "Sinnar", "Lasalgaon"], 6))
    assert out["transcript"].startswith("लासलगाव") and out["language_code"] == "hi-IN" and out["cost_rs"] == 0.049
    body = seen[0].content.decode("utf-8", "replace")
    assert 'name="model"' in body and "saaras:v4" in body and '["Lasalgaon", "Sinnar"]' in body
    assert seen[0].headers["api-subscription-key"] == "k"
    audio, meta = asyncio.run(sp.speak("ट्रक कहाँ भेजें", None))
    sent = json.loads(seen[1].content)
    assert audio == b"ID3fake" and sent["model"] == "bulbul:v4-flash" and sent["language_code"] == "hi-IN"
    assert sent["speaker"] == "aparna_hi_customer" and sent["enable_preprocessing"] is True and meta["chars"] == len("ट्रक कहाँ भेजें")


class FakeSpeech:
    async def transcribe(self, audio, filename, content_type, keyterms, seconds=None):
        assert "Lasalgaon" in keyterms and "Sinnar" in keyterms        # names come from the MCP server
        return {"transcript": "What did red onion fetch at Lasalgaon on 10 Dec?", "language_code": "en-IN",
                "cost_rs": 0.02}

    async def speak(self, text, language_code=None):
        return b"ID3", {"language_code": "en-IN", "speaker": "x", "chars": len(text), "cost_rs": tts_cost_rs(text)}


@pytest.fixture(scope="module")
def client(tmp_path_factory, monkeypatch_module):
    from mandi_desk.server import srv
    monkeypatch_module.setattr("mandi_desk.chat.TRACE_DIR", tmp_path_factory.mktemp("traces"))
    monkeypatch_module.setattr(appmod, "MCP_FACTORY", lambda: Client(srv))
    monkeypatch_module.setattr(appmod, "MODEL_FACTORY", FakeModel)
    monkeypatch_module.setattr(appmod, "SPEECH_FACTORY", FakeSpeech)
    with TestClient(appmod.app) as c:
        yield c


def test_voice_round_trip_through_the_app(client):
    assert client.get("/api/health").json()["voice"] is True
    heard = client.post("/api/stt", files={"file": ("q.webm", io.BytesIO(b"x"), "audio/webm")}, data={"seconds": "3"}).json()
    r = client.post("/api/chat", json={"message": heard["transcript"]}).json()
    assert r["facts"]["A1"]["value"] == 2300 and r["language"] == "en-IN"
    est = client.post("/api/tts/estimate", json={"text": r["reply"]}).json()
    assert "[A" not in est["text"] and est["cost_rs"] == tts_cost_rs(est["text"])
    audio = client.post("/api/tts", json={"text": r["reply"]})
    assert audio.status_code == 200 and audio.content == b"ID3" and audio.headers["x-cost-rs"]
    assert client.get("/api/stats").json()["speech_cost_rs"] > 0


def test_oversized_recording_is_refused(client):
    big = io.BytesIO(b"0" * (appmod.MAX_AUDIO_BYTES + 1))
    assert client.post("/api/stt", files={"file": ("q.webm", big, "audio/webm")}).status_code == 413
