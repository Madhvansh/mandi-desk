# Notes for coding agents

- Run the tests with `.venv/Scripts/python -m pytest -q` (Windows) or `python -m pytest -q`. They need no key.
- Never invent or edit a data row. Every number a tool returns must trace to lines of `data/prices.csv`;
  the `line` column equals the file's line number (line 1 is the header).
- The chat service (`chat.py`, `app.py`, `export.py`, `numbers.py`, `static/`) is a plain MCP client: it must
  not name a tool or import data code. `tests/test_brief_law.py` enforces this. Tool meaning lives in the server.
- Tests first for any rule change: a hand-checkable fixture in `tests/test_rule.py`, then the real-data pin.
- The solver is exact; `tests/test_solver.py` compares it with brute force. Keep that test passing.
- Do not read or print `.env`. Only `.env.example` is committed.
