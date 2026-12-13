"""Brief sentences that code can break, checked mechanically (see work/00_BRIEF_LAW.md)."""
import pathlib
import re

ROOT = pathlib.Path(__file__).resolve().parents[1]
TOOLS = ["dataset_info", "get_prices", "compare_prices", "plan_trucks", "check_trip_quote"]
CHAT_SIDE = ["src/mandi_desk/chat.py", "src/mandi_desk/app.py", "src/mandi_desk/export.py",
             "src/mandi_desk/numbers.py", "src/mandi_desk/speech.py", "static/app.js", "static/index.html"]


def test_B15_chat_service_names_no_tool():
    """'The chat service should discover the MCP tools': it holds no tool name or schema of its own."""
    for f in CHAT_SIDE:
        text = (ROOT / f).read_text(encoding="utf-8")
        for t in TOOLS:
            assert t not in text, f"{f} names the tool {t}"


def test_chat_service_never_touches_the_database():
    for f in CHAT_SIDE:
        if not f.endswith(".py"):
            continue
        text = (ROOT / f).read_text(encoding="utf-8")
        assert not re.search(r"^\s*(from\s+(\.|mandi_desk\.)(db|rule|tools|solver|server|sheets)\b|import\s+duckdb)",
                             text, re.M), f"{f} reaches past MCP"
        assert "duckdb" not in text and "prices.csv" not in text


def test_B16_no_router_picks_the_tool():
    """'let the model select a tool': the service sends every discovered tool and no tool_choice."""
    text = (ROOT / "src/mandi_desk/chat.py").read_text(encoding="utf-8")
    assert "tool_choice" not in text and '"tools": tools' in text


def test_B18_result_goes_back_to_the_model():
    text = (ROOT / "src/mandi_desk/chat.py").read_text(encoding="utf-8")
    assert '"role": "tool"' in text and "tool_call_id" in text


def test_B20_the_image_holds_everything_the_tests_read():
    """'Include a test that ... runs without model credits': the README also offers to run the tests inside the
    container, so every repo path a test reads must be copied into the image (scripts/ once was not)."""
    import pytest
    if not (ROOT / "Dockerfile").exists():
        pytest.skip("running inside the image, which needs no Dockerfile")
    copied = {m.group(1).rstrip("/") for m in re.finditer(r"^COPY\s+(\S+)\s", (ROOT / "Dockerfile").read_text(), re.M)}
    read = set()
    for f in (ROOT / "tests").glob("*.py"):
        read |= set(re.findall(r'(?:ROOT|parents\[1\]) / "([A-Za-z_.]+)"', f.read_text(encoding="utf-8")))
    read -= {"Dockerfile"}                 # this test's own read, made outside the image only
    assert read and read <= copied | {"tests"}, f"tests read {sorted(read - copied)}, which the image lacks"
