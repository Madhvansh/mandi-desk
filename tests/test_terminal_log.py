"""The service's terminal (docker compose logs chat): for each turn, one line for the tool call (its name and
the arguments the model chose) and one for its result (how many facts, from which CSV lines). Never a payload."""
import json

import pytest
from fastapi.testclient import TestClient
from mcp import Client

import mandi_desk.app as appmod
from fake_model import FakeModel
from mandi_desk.chat import clip, result_line


def test_result_line_on_a_hand_made_result():
    env = {"answer": {"x": 1}, "lines_used": [5, 9, 12, 40],
           "facts": [{"id": "1", "label": "price at A", "value": 2300, "unit": "rs_per_qtl", "lines": [9]},
                     {"id": "2", "label": "price at B", "value": 2250, "unit": "rs_per_qtl", "lines": [12]},
                     {"id": "3", "label": "days both reported", "value": 4, "unit": "days", "lines": [5, 9, 12, 40]},
                     {"id": "4", "label": "gain", "value": 50, "unit": "rs_per_qtl"}]}
    assert result_line(env, {}, False) == "4 facts from 4 CSV lines (5 to 40) figures read straight from lines 9, 12"
    no = {"answer": None, "reason": "A has no Onion rows on 10 Nov 2026", "lines_used": [7],
          "facts": [{"id": "1", "label": "why", "value": "A has no Onion rows", "unit": "text", "lines": [7]}]}
    assert result_line(no, {}, False) == "no answer: A has no Onion rows on 10 Nov 2026; 1 fact from 1 CSV line (7)"
    assert result_line({}, {"error": "no tool called x"}, True) == "error: no tool called x"
    assert clip("a  b\nc", 10) == "a b c" and clip("x" * 50, 10) == "x" * 9 + "…"


@pytest.fixture()
def client(tmp_path, monkeypatch):
    from mandi_desk.server import srv
    monkeypatch.setattr("mandi_desk.chat.TRACE_DIR", tmp_path)
    monkeypatch.setattr("mandi_desk.app.TRACE_DIR", tmp_path)
    monkeypatch.setattr(appmod, "MCP_FACTORY", lambda: Client(srv))
    monkeypatch.setattr(appmod, "MODEL_FACTORY", FakeModel)
    monkeypatch.setenv("SARVAM_API_KEY", "sk-test-NEVER-PRINT-THIS")
    with TestClient(appmod.app) as c:
        yield c


def test_a_turn_prints_the_call_and_its_result_on_the_real_data(client, capsys):
    capsys.readouterr()
    r = client.post("/api/chat", json={"message": "What did red onion fetch at Lasalgaon on 10 Dec?"}).json()
    lines = [ln for ln in capsys.readouterr().out.splitlines() if ln.startswith(f"[{r['conversation_id']}] ")]
    kinds = [ln.split("] ", 1)[1].split(":", 1)[0] for ln in lines]
    assert kinds == ["question", "tool call A", "tool result A", "reply"]
    call = r["calls"][0]
    assert lines[1].split(": ", 1)[1] == call["tool"] + " " + json.dumps(call["args"], ensure_ascii=False)
    # README question 1: the price comes from line 26148 of the CSV
    assert "4 facts from 1 CSV line (26148)" in lines[2]
    assert "figures checked against the facts, 0 flagged" in lines[3]
    out = "\n".join(lines)
    assert "NEVER-PRINT" not in out and '"facts"' not in out and max(len(ln) for ln in lines) < 700


def test_the_rule_question_names_the_rows_its_prices_come_from(client, capsys):
    capsys.readouterr()
    r = client.post("/api/chat", json={"message": "Plan 160 qtl of red onion, 70 qtl trucks, at most one per mandi"}).json()
    lines = [ln for ln in capsys.readouterr().out.splitlines() if ln.startswith(f"[{r['conversation_id']}] tool result A")]
    env = r["calls"][0]["envelope"]
    assert len(lines) == 1 and f"{len(env['facts'])} facts from {len(env['lines_used'])} CSV lines" in lines[0]
    # README question 2: Lasalgaon, Nashik and Sinner's prices are lines 26274, 26278 and 26282
    assert "figures read straight from lines 26274, 26278, 26282" in lines[0]


def test_a_console_that_cannot_print_rupee_signs_does_not_fail_the_turn(monkeypatch, capsys):
    import builtins
    import mandi_desk.chat as chat
    real, seen = builtins.print, []

    def cp1252_print(*a, **k):
        a[0].encode("cp1252")
        seen.append(a[0])
        real(*a, **k)

    monkeypatch.setattr(builtins, "print", cp1252_print)
    chat.say("[x] question: लासलगांव ₹2,300 → ?")
    assert len(seen) == 1 and seen[0].startswith("[x] question: \\u0932") and seen[0].isascii()
