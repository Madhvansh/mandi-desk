# Mandi desk

A chat app for the market manager of a farmer producer organisation (FPO) near Lasalgaon, Nashik. Every evening the manager decides where tomorrow's onion trucks go: the home mandi or another yard in reach. Today they do this with Agmarknet price sheets and a calculator. Mandi desk answers from the same data, applies the manager's own rules, and shows where every number comes from.

- **Data:** Agmarknet daily prices for Maharashtra onion, tomato and potato, 1 Jun to 11 Dec 2026 (26,354 rows), plus road distances between 73 mandis around Nashik. See [data/README.md](data/README.md) for what was measured in it.
- **Model:** DeepSeek V4.1 Flash through Sarvam Token Factory.
- **Tools:** an MCP server with five read-only tools over a DuckDB copy of the CSVs.

## Run it

You need Docker (Compose v2.24 or later) and a Sarvam API key.

```
cp .env.example .env        # then put your key after SARVAM_API_KEY=
docker compose up --build
```

Open **http://localhost:8080**. If that port is taken, run `MANDI_PORT=8090 docker compose up --build` and open port 8090.

Without Docker (Python 3.11+): `pip install -e ".[test]"`, then `python -m mandi_desk.app`. The chat service starts the MCP server itself over stdio.

## Run the tests

```
python -m pytest -q                                  # or: docker compose run --rm chat python -m pytest -q
```

The tests need no key and no network. `tests/test_rule.py` checks the truck rule on a small input you can check by hand. `tests/test_tools.py` checks each tool's answer against known rows of the CSV.

## Three questions to try

**1. A lookup.** *What did red onion fetch at Lasalgaon on 10 Dec 2026?*
The modal price was ₹2,300 a quintal, with a range of ₹700 to ₹2,880. This comes from line 26148 of `data/prices.csv`: `sed -n '26148p' data/prices.csv`.

**2. A rule and a recommendation.** *I have 160 quintals of red onion at Lasalgaon and our trucks carry 70 quintals. At most one truck per mandi, within 150 km. Where should each truck go, and how much more do we make than selling everything at Lasalgaon?*

The plan:

| Truck | Load | Destination | Road distance |
| --- | --- | --- | --- |
| 1 | 70 qtl | Nashik | 56.8 km |
| 2 | 70 qtl | Sinner | 48.4 km |
| — | 20 qtl | Lasalgaon (sold at home) | — |

- **Money:** the plan is worth ₹3,50,964 against ₹3,34,880 for selling everything at Lasalgaon, so ₹16,084 more. The one-truck-per-mandi rule costs ₹2,828.
- **Defaults** (each one shown in the reply): truck ₹80 per km; handling ₹7 a quintal; commission paid by the buyer; the latest price in the 7 days to 11 Dec; "Pole" onion counted as Red.
- **Scope:** the tool compares every mandi within 150 km that reported on at least 4 of those 7 days, and explains each one it left out.

**3. A question the data can't answer.** *How many quintals of onion arrived at Lasalgaon yesterday?*
The data holds prices, not arrival quantities. The app checks what the data covers, says so, and offers that day's prices instead.

## How to check an answer

- **Live check:** every figure in a reply carries a fact id such as `[A3]`, meaning fact 3 of tool call A. Before the reply is shown, the service matches each figure to the tool's facts. A verified figure shows green and links to its row; a figure that is not among the facts shows red.
- **Receipt:** under each reply you get the tool call and its arguments, the rule applied, the assumptions, what was left out and why, and the CSV line numbers with a `sed` command to print them.
- **Excel download:** its formulas point at the source rows. Change the truck cost on the Inputs sheet and the plan total recomputes in the spreadsheet itself.

## Layout

- `src/mandi_desk/server.py`: the MCP server (tools, row resources). It runs on Streamable HTTP in compose and on stdio otherwise.
- `src/mandi_desk/rule.py`, `solver.py`: the truck plan. It is exact: it picks the best placement of the loads under the per-mandi limit, and gives the runner-up plan and how far each price can fall before the plan changes.
- `src/mandi_desk/chat.py`: the chat service, an MCP client on Token Factory. It names no tool: everything it knows comes from discovery.
- `src/mandi_desk/numbers.py`: the number check.
- `static/`: the page.
- `data/`: the CSVs and how they were fetched (`scripts/`).
- [DESIGN.md](DESIGN.md): the design note. `transcripts/`: the coding-agent sessions.
