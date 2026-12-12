"""B17 'call it through MCP': the server over real transports, as the chat service and docker compose use it."""
import asyncio
import os
import socket
import subprocess
import sys
import time
from pathlib import Path

from mcp import Client, StdioServerParameters

ROOT = Path(__file__).resolve().parents[1]
ENV = {**os.environ, "PYTHONPATH": str(ROOT / "src")}


async def exercise(client) -> None:
    async with client as c:
        names = [t.name for t in (await c.list_tools()).tools]
        assert names == ["dataset_info", "get_prices", "compare_prices", "plan_trucks", "check_trip_quote"]
        assert "max_trucks_per_mandi=1" in (c.instructions or "")
        r = await c.call_tool("get_prices", {"commodity": "Onion", "market": "Lasalgaon", "date": "2026-12-10",
                                             "variety": "Red"})
        assert r.structured_content["lines_used"] == [26148]
        row = (await c.read_resource("mandi://prices/26148")).contents[0].text
        assert row.splitlines()[1].endswith(",2300.0") or row.splitlines()[1].endswith(",2300")
        rows = (await c.read_resource("mandi://rows/26148,22512")).contents[0].text.splitlines()
        assert len(rows) == 3 and rows[1].startswith("22512,")


def test_stdio_subprocess():
    params = StdioServerParameters(command=sys.executable, args=["-m", "mandi_desk.server"], env=ENV, cwd=str(ROOT))
    asyncio.run(exercise(Client(params)))


def test_streamable_http():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    p = subprocess.Popen([sys.executable, "-m", "mandi_desk.server", "--http", "--port", str(port)], env=ENV,
                         cwd=str(ROOT), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        for _ in range(120):
            try:
                socket.create_connection(("127.0.0.1", port), timeout=0.5).close()
                break
            except OSError:
                time.sleep(0.25)
        asyncio.run(exercise(Client(f"http://127.0.0.1:{port}/mcp")))
    finally:
        p.terminate()
        p.wait(timeout=15)
