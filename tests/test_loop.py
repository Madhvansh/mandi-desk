"""The loop with the fake model (no key, no network): discovery, MCP calls, references, diff, export."""
import io, os
os.environ["FAKE_MODEL"] = "1"
import pytest
from fastapi.testclient import TestClient
from openpyxl import load_workbook
from mandi_desk.app import app

@pytest.fixture(scope="module")
def client(tmp_path_factory):
    os.environ["MANDI_TRACES"] = str(tmp_path_factory.mktemp("traces"))
    with TestClient(app) as c:
        yield c

def test_tools_offered_equal_server_list(client):
    h = client.get("/api/health").json()
    assert h["tools"] == sorted(["dataset_info", "get_prices", "compare_prices", "plan_trucks", "check_trip_quote"])
    assert h["model"] == "fake"

def test_lookup_turn_is_cited_and_clean(client):
    r = client.post("/api/chat", json={"message": "What did red onion fetch at Lasalgaon on 10 Dec?"}).json()
    assert r["calls"][0]["tool"] == "get_prices" and r["calls"][0]["letter"] == "A"
    assert r["facts"]["A1"]["value"] == 2300 and r["facts"]["A1"]["lines"] == [26148]
    assert "[A1]" in r["reply"] and r["clean"] and r["check_counts"].get("ok", 0) >= 1

def test_follow_up_diff_and_letters(client):
    r1 = client.post("/api/chat", json={"message": "Plan 160 qtl of red onion trucks, at most one per mandi"}).json()
    cid = r1["conversation_id"]
    assert r1["calls"][0]["tool"] == "plan_trucks" and r1["calls"][0]["diff"] == ""
    r2 = client.post("/api/chat", json={"conversation_id": cid, "message": "Same plan but 100 qtl trucks"}).json()
    assert r2["calls"][0]["letter"] == "B"
    assert "truck capacity qtl" in r2["calls"][0]["diff"] and "→ 100.0" in r2["calls"][0]["diff"]
    x = client.get(f"/api/export/{cid}/A")
    assert x.status_code == 200 and x.content[:2] == b"PK"
    wb = load_workbook(io.BytesIO(x.content))
    assert "Plan" in wb.sheetnames and str(wb["Plan"]["H2"].value).startswith("=")
    t = client.get(f"/api/trace/{cid}")
    assert t.status_code == 200 and '"event": "tool"' in t.text

def test_unanswerable_goes_to_dataset_info(client):
    r = client.post("/api/chat", json={"message": "How much onion arrived at Lasalgaon yesterday?"}).json()
    assert r["calls"][0]["tool"] == "dataset_info"

def test_stats(client):
    s = client.get("/api/stats").json()
    assert s["turns"] >= 3 and "plan_trucks" in s["tools"]
