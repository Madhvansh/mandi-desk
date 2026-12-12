import asyncio, json
import duckdb
import pytest
from mcp import Client
from mandi_desk.server import srv
from mandi_desk.db import store

def run(coro):
    return asyncio.run(coro)

def test_tools_listed_read_only_flat_schema():
    async def go():
        async with Client(srv) as c:
            return (await c.list_tools()).tools
    tools = run(go())
    assert [t.name for t in tools] == ["dataset_info", "get_prices", "compare_prices", "plan_trucks", "check_trip_quote"]
    for t in tools:
        assert t.annotations.read_only_hint and not t.annotations.destructive_hint
        assert "$ref" not in json.dumps(t.input_schema)

def test_call_returns_model_view_and_envelope():
    async def go():
        async with Client(srv) as c:
            return await c.call_tool("get_prices", {"commodity": "Onion", "market": "Lasalgaon", "date": "2026-12-10", "variety": "Red"})
    r = run(go())
    view = json.loads(r.content[0].text)
    assert view["facts"][0]["value"] == 2300 and "lines" not in view["facts"][0]
    assert r.structured_content["lines_used"] == [26148]
    assert r.structured_content["resources"] == ["mandi://prices/26148"]

def test_citation_is_a_resource():
    async def go():
        async with Client(srv) as c:
            return await c.read_resource("mandi://prices/26148")
    text = run(go()).contents[0].text
    assert text.splitlines()[1].startswith("26148,Maharashtra,Nashik,APMC Lasalgaon,Onion,Red")

def test_database_is_read_only():
    with pytest.raises(duckdb.Error):
        store().q("CREATE TABLE x (a INT)")
    with pytest.raises(duckdb.Error):
        store().q("SELECT * FROM read_csv('data/prices.csv')")
