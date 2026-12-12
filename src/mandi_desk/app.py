"""The chat service: the page, the chat API, stats, traces and the Excel download.

Run:  python -m mandi_desk.app    (http://127.0.0.1:8080)
It reaches the MCP server over a real MCP transport: Streamable HTTP when MCP_URL is set (docker compose),
otherwise it starts the server as a stdio subprocess, as desktop MCP clients do. It never imports the server.
"""
from __future__ import annotations

import contextlib
import os
import sys
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from mcp import Client, StdioServerParameters
from pydantic import BaseModel, Field

from .chat import ROOT, TRACE_DIR, Desk, TokenFactory
from .export import lines_needed, render

STATIC = Path(os.environ.get("MANDI_STATIC", ROOT / "static"))
MCP_FACTORY = None     # tests may set a callable returning an MCP client
MODEL_FACTORY = None   # tests may set a callable returning a model


def load_key() -> str | None:
    key = os.environ.get("SARVAM_API_KEY")
    if key:
        return key.strip()
    p = ROOT / ".env"
    if p.exists():
        for line in p.read_text(encoding="utf-8").splitlines():
            if line.startswith("SARVAM_API_KEY="):
                return line.split("=", 1)[1].strip().strip('"') or None
    return None


class NoKey:
    model = "none"

    async def complete(self, messages, tools):
        raise RuntimeError("SARVAM_API_KEY is not set: put it in .env (see .env.example)")


def mcp_client():
    if MCP_FACTORY is not None:
        return MCP_FACTORY()
    url = os.environ.get("MCP_URL")
    if url:
        return Client(url)
    env = {k: v for k, v in os.environ.items() if k.startswith(("MANDI_", "PATH", "SYSTEMROOT", "PYTHON", "TEMP", "TMP"))}
    env["PYTHONPATH"] = str(ROOT / "src") + os.pathsep + os.environ.get("PYTHONPATH", "")
    return Client(StdioServerParameters(command=sys.executable, args=["-m", "mandi_desk.server"], env=env, cwd=str(ROOT)))


@contextlib.asynccontextmanager
async def lifespan(app: FastAPI):
    async with mcp_client() as client:
        if MODEL_FACTORY is not None:
            model = MODEL_FACTORY()
        else:
            key = load_key()
            model = TokenFactory(key) if key else NoKey()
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
    return {"ok": True, "tools": sorted(d.tool_names), "model": getattr(d.model, "model", "?")}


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
    if call is None or not call.envelope.get("facts"):
        raise HTTPException(404, "no such call")
    rows = await d.read_rows(lines_needed(call.envelope))
    return Response(render(call.envelope, rows),
                    media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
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
