"""The chat service: the page, the chat API, stats, traces and the Excel download.

Run:  python -m mandi_desk.app    (http://127.0.0.1:8080)
The MCP server runs in-process unless MCP_URL points at a separate one (docker compose does that).
"""
from __future__ import annotations

import contextlib
import os
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from mcp import Client
from pydantic import BaseModel, Field

from .chat import TRACE_DIR, Desk, FakeModel, TokenFactory
from .db import ROOT, store
from .export import workbook_for

STATIC = Path(os.environ.get("MANDI_STATIC", ROOT / "static"))


def load_key() -> str | None:
    key = os.environ.get("SARVAM_API_KEY")
    if key:
        return key.strip()
    for p in (ROOT / ".env",):
        if p.exists():
            for line in p.read_text(encoding="utf-8").splitlines():
                if line.startswith("SARVAM_API_KEY="):
                    return line.split("=", 1)[1].strip().strip('"') or None
    return None


@contextlib.asynccontextmanager
async def lifespan(app: FastAPI):
    store()
    url = os.environ.get("MCP_URL")
    if url:
        client_ctx = Client(url)
    else:
        from .server import srv
        client_ctx = Client(srv)
    async with client_ctx as client:
        key = None if os.environ.get("FAKE_MODEL") == "1" else load_key()
        model = TokenFactory(key) if key else FakeModel()
        app.state.desk = Desk(client, model)
        await app.state.desk.discover()
        yield


app = FastAPI(title="Mandi desk", lifespan=lifespan)


class ChatIn(BaseModel):
    message: str = Field(min_length=1, max_length=2000)
    conversation_id: str | None = None


@app.get("/api/health")
async def health():
    d = app.state.desk
    return {"ok": True, "tools": sorted(d.tool_names), "model": getattr(d.model, "model", "?"),
            "data_last_date": store().last_date.isoformat()}


@app.post("/api/chat")
async def chat(body: ChatIn):
    return JSONResponse(await app.state.desk.turn(body.conversation_id, body.message))


@app.get("/api/stats")
async def stats():
    return app.state.desk.stats_view()


@app.get("/api/trace/{cid}")
async def trace(cid: str):
    if not cid.isalnum():
        raise HTTPException(400, "bad id")
    p = TRACE_DIR / f"{cid}.jsonl"
    if not p.exists():
        raise HTTPException(404, "no such conversation")
    return Response(p.read_text(encoding="utf-8"), media_type="application/x-ndjson")


@app.get("/api/export/{cid}/{letter}")
async def export(cid: str, letter: str):
    d = app.state.desk
    c = d.convs.get(cid)
    call = next((x for x in (c.calls if c else []) if x.letter == letter), None)
    if call is None or not call.envelope:
        raise HTTPException(404, "no such call")
    data = workbook_for(call.tool, call.envelope, store())
    return Response(data, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": f'attachment; filename="mandi-desk-{call.tool}-{letter}.xlsx"'})


@app.get("/")
async def index():
    return FileResponse(STATIC / "index.html")


if STATIC.exists():
    app.mount("/static", StaticFiles(directory=STATIC), name="static")


def main():
    import uvicorn
    uvicorn.run("mandi_desk.app:app", host=os.environ.get("HOST", "127.0.0.1"), port=int(os.environ.get("PORT", "8080")))


if __name__ == "__main__":
    main()
