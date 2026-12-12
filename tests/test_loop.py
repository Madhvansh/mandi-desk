"""The chat service end to end with the scripted model (no key, no network): discovery, MCP calls, fact ids,
follow-up diff and deltas, Excel export, traces, stats."""
import io

import pytest
from fastapi.testclient import TestClient
from mcp import Client
from openpyxl import load_workbook

import mandi_desk.app as appmod
from fake_model import FakeModel
from xlcalc import Book


@pytest.fixture(scope="module")
def client(tmp_path_factory, monkeypatch_module):
    from mandi_desk.server import srv
    monkeypatch_module.setattr("mandi_desk.chat.TRACE_DIR", tmp_path_factory.mktemp("traces"))
    monkeypatch_module.setattr("mandi_desk.app.TRACE_DIR", __import__("mandi_desk.chat", fromlist=["x"]).TRACE_DIR)
    monkeypatch_module.setattr(appmod, "MCP_FACTORY", lambda: Client(srv))
    monkeypatch_module.setattr(appmod, "MODEL_FACTORY", FakeModel)
    with TestClient(appmod.app) as c:
        yield c


def test_tools_offered_equal_server_list(client):
    h = client.get("/api/health").json()
    assert h["tools"] == sorted(["dataset_info", "get_prices", "compare_prices", "plan_trucks", "check_trip_quote"])
    assert h["model"] == "fake"


def test_system_prompt_carries_server_instructions(client):
    d = appmod.app.state.desk
    assert "From the data server:" in d.system and "max_trucks_per_mandi=1" in d.system
    assert d.names.get("vinchur") == "Lasalgaon(Vinchur)"


def test_lookup_turn_is_cited_and_clean(client):
    r = client.post("/api/chat", json={"message": "What did red onion fetch at Lasalgaon on 10 Dec?"}).json()
    assert r["calls"][0]["tool"] == "get_prices" and r["calls"][0]["letter"] == "A"
    assert r["facts"]["A1"]["value"] == 2300 and r["facts"]["A1"]["lines"] == [26148]
    assert "[A1]" in r["reply"] and r["clean"] and r["check_counts"].get("ok", 0) >= 1


def test_follow_up_diff_deltas_and_live_workbook(client):
    r1 = client.post("/api/chat", json={"message": "Plan 160 qtl of red onion trucks, at most one per mandi"}).json()
    cid = r1["conversation_id"]
    env = r1["calls"][0]["envelope"]
    assert r1["calls"][0]["tool"] == "plan_trucks" and r1["calls"][0]["diff"] == ""
    assert env["agreement"]["status"] in ("unavailable", "agree")
    r2 = client.post("/api/chat", json={"conversation_id": cid, "message": "Same plan but 100 qtl trucks"}).json()
    c2 = r2["calls"][0]
    assert c2["letter"] == "B" and "truck capacity qtl" in c2["diff"] and "→ 100.0" in c2["diff"]
    deltas = {f["label"].split(" since")[0]: f["value"] for f in c2["envelope"]["facts"] if f["label"].startswith("Change in")}
    a1, a2 = env["answer"], c2["envelope"]["answer"]
    assert deltas["Change in plan total"] == round(a2["plan_total_rs"] - a1["plan_total_rs"], 2)
    x = client.get(f"/api/export/{cid}/A")
    assert x.status_code == 200 and x.content[:2] == b"PK"
    wb = load_workbook(io.BytesIO(x.content))
    assert wb.sheetnames[:2] == ["Plan", "Inputs"] and "Rows" in wb.sheetnames and "Facts" in wb.sheetnames
    book = Book(wb)
    n = len(a1["trucks"])
    total, home, gain = (book.value("Plan", "H", n + 3), book.value("Plan", "H", n + 4), book.value("Plan", "H", n + 5))
    assert abs(total - a1["plan_total_rs"]) < 0.01 and abs(gain - a1["gain_rs"]) < 0.01
    assert abs(home - a1["home_total_rs"]) < 0.01
    # the sheet is live: a dearer truck changes the total exactly as the arithmetic says (same assignment)
    wb["Inputs"]["B1"].value = 90
    book2 = Book(wb)
    expect = sum(t["qtl"] * t["net_per_qtl"] - 90 * t["road_km"] for t in a1["trucks"])
    assert abs(book2.value("Plan", "H", n + 3) - expect) < 0.01
    t = client.get(f"/api/trace/{cid}")
    assert t.status_code == 200 and '"event": "tool"' in t.text


def test_quote_workbook_matches_tool(client):
    r = client.post("/api/chat", json={"message": "The transporter quotes 1400 for the trip"}).json()
    env = r["calls"][0]["envelope"]
    a = env["answer"]
    x = client.get(f"/api/export/{r['conversation_id']}/A")
    book = Book(load_workbook(io.BytesIO(x.content)))
    n = len(a["days"])
    assert book.value("Days", "B", n + 3) == a["wins"] == 2
    assert book.value("Days", "B", n + 4) == a["break_even_quote_rs"] == 666
    assert book.value("Days", "B", n + 5) == a["max_quote_for_k_rs"] == 999


def test_unanswerable_goes_to_dataset_info(client):
    r = client.post("/api/chat", json={"message": "How much onion arrived at Lasalgaon yesterday?"}).json()
    assert r["calls"][0]["tool"] == "dataset_info"


def test_stats(client):
    s = client.get("/api/stats").json()
    assert s["turns"] >= 4 and "plan_trucks" in s["tools"]
