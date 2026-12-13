"""Voice for the chat page: the manager speaks the question (Sarvam Saaras v4) and can listen to the checked
answer (Sarvam Bulbul v4-flash). Same API key as the chat model. Part of the chat service: it knows no tool.

Costs (pay-as-you-go, from docs.sarvam.ai pricing): speech-to-text Rs 0.49 a minute, billed per second;
text-to-speech Rs 2.00 per 1,000 characters, so listening is opt-in per reply and the page shows the cost first.
"""
from __future__ import annotations

import json
import re

import httpx

STT_URL = "https://api.sarvam.ai/speech-to-text"
TTS_URL = "https://api.sarvam.ai/text-to-speech"
STT_RS_PER_MIN = 0.49
TTS_RS_PER_1K_CHARS = 2.00
TTS_MAX_CHARS = 1000
VOICES = {"hi-IN": "aparna_hi_customer", "mr-IN": "ishita_mr_conversational", "en-IN": "simran_en_customer"}
MARATHI = re.compile(r"(आहे|आणि|नाही|च्या|मध्ये|किती|पाठव|गाडी|विक|दिवस|जास्त|सगळ|झाली|होती|होता)")
HINDI = re.compile(r"(है|और|नहीं|का |की |के |में|कितना|भेज|ट्रक|बेच|दिन|ज़्यादा|ज्यादा|था|थी)")
CITE = re.compile(r"\s*\[[A-Z]{1,2}\d{1,3}\]")


def guess_language(text: str) -> str:
    """hi-IN, mr-IN or en-IN from the script and a few common words (both Hindi and Marathi use Devanagari)."""
    if not re.search(r"[ऀ-ॿ]", text):
        return "en-IN"
    return "mr-IN" if len(MARATHI.findall(text)) > len(HINDI.findall(text)) else "hi-IN"


def speakable(reply: str) -> str:
    """The reply as it should be read aloud: no fact ids, no markdown, at most TTS_MAX_CHARS characters."""
    t = CITE.sub("", reply)
    t = re.sub(r"[*_#`]+", "", t)
    t = re.sub(r"^\s*[-•]\s+", "", t, flags=re.M)
    t = re.sub(r"\s*\n+\s*", " ", t).strip()
    if len(t) > TTS_MAX_CHARS:
        cut = t[:TTS_MAX_CHARS]
        t = cut[:max(cut.rfind("। "), cut.rfind(". "), 200) + 1]
    return t


def tts_cost_rs(text: str) -> float:
    return round(len(text) / 1000 * TTS_RS_PER_1K_CHARS, 4)


class Speech:
    def __init__(self, key: str, transport=None):
        self.key = key
        self.http = httpx.AsyncClient(timeout=httpx.Timeout(60.0, connect=10.0), transport=transport)

    async def transcribe(self, audio: bytes, filename: str, content_type: str, keyterms: list[str],
                         seconds: float | None = None) -> dict:
        data = {"model": "saaras:v4", "mode": "transcribe", "language_code": "unknown"}
        terms = [k for k in dict.fromkeys(keyterms) if 0 < len(k) <= 64][:50]
        if terms:
            data["keyterms"] = json.dumps(terms, ensure_ascii=False)
        r = await self.http.post(STT_URL, headers={"api-subscription-key": self.key}, data=data,
                                 files={"file": (filename, audio, content_type or "application/octet-stream")})
        if r.status_code != 200:
            raise RuntimeError(f"speech-to-text HTTP {r.status_code}: {r.text[:200]}")
        j = r.json()
        return {"transcript": j.get("transcript") or "", "language_code": j.get("language_code"),
                "language_probability": j.get("language_probability"), "request_id": j.get("request_id"),
                "cost_rs": round((seconds or 0) / 60 * STT_RS_PER_MIN, 4) if seconds else None}

    async def speak(self, text: str, language_code: str | None = None) -> tuple[bytes, dict]:
        lang = language_code if language_code in VOICES else guess_language(text)
        body = {"text": text, "language_code": lang, "model": "bulbul:v4-flash", "speaker": VOICES[lang],
                "pace": 0.9, "enable_preprocessing": True, "output_audio_codec": "mp3"}
        r = await self.http.post(TTS_URL, headers={"api-subscription-key": self.key}, json=body)
        if r.status_code != 200:
            raise RuntimeError(f"text-to-speech HTTP {r.status_code}: {r.text[:200]}")
        import base64
        audios = r.json().get("audios") or []
        if not audios:
            raise RuntimeError("text-to-speech returned no audio")
        return base64.b64decode(audios[0]), {"language_code": lang, "speaker": VOICES[lang], "chars": len(text),
                                             "cost_rs": tts_cost_rs(text)}
