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

The 449 tests need no key and no network. `tests/test_rule.py` checks the truck rule on a small input you can check by hand. `tests/test_tools.py` checks each tool's answer against known rows of the CSV. `tests/test_brief_law.py` checks brief sentences mechanically: the chat service names no tool, never touches the data, and sends every tool result back to the model.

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
- **Scope:** the tool compares every mandi within 150 km that reported on at least 4 of those 7 days (21 here, each summarized from its own reports), and explains each one it left out.
- **Is the rule any good?** Beside the plan, the tool replays the same rule on the last 60 days, using only prices known the day before. For one full truck from Lasalgaon, it went out on 13 of 34 decision days and beat home by more than ₹10 a quintal on 6; averaged over the 31 days with a result (a day at home counts as zero), it made ₹3.39 a quintal less than selling at home. The whole plan, replayed over 32 days, would have made ₹2,16,918 less. The page draws each replayed day as a coloured cell.

**3. A question the data can't answer.** *How many quintals of onion arrived at Lasalgaon yesterday?*
The data holds prices, not arrival quantities. The app checks what the data covers, says so, and offers that day's prices instead.

**Also try a transporter's quote.** *A transporter quotes ₹1,400 for the whole trip to take 20 quintals of red onion from Vinchur to Lasalgaon. Over 5 to 11 Dec 2026, on how many days would that trip have beaten selling at Vinchur?* On 2 of the 6 days both yards reported. The break-even quote over those days is ₹666.

## How to check an answer

- **Live check:** every figure in a reply carries a fact id such as `[A3]`, meaning fact 3 of tool call A. Before the reply is shown, the service matches each figure to the tool's facts. A verified figure shows green and links to its row; a figure that is not among the facts shows red. It also reads the words around a loss: "₹3.39 a quintal more than home" for a loss of ₹3.39 shows red, in English, Hindi or Marathi, and so does a minus sign on a gain.
- **Receipt:** under each reply you get the tool call and its arguments, the rule applied, the assumptions, what was left out and why, and the CSV line numbers with a `sed` command to print them.
- **Card:** beside the reply, the tool's own answer as a table (the trucks, or each day of a quote), with the track record drawn day by day. Every number on a card is a tool fact, so it can't carry a model's mistake. A truck plan also gives a message for the drivers to copy or open in WhatsApp.
- **Excel download:** its formulas point at the source rows. Change the truck cost on the Inputs sheet and the plan total recomputes in the spreadsheet itself.
- **Second implementation:** `checker/` recomputes each answer separately, in pandas, from the same inputs. When pandas is installed, the receipt shows whether the two agree.

## Voice

The manager can speak the question in Marathi, Hindi or English (the microphone button), using Sarvam Saaras v4. The recogniser is biased toward the yard names people say around Nashik, such as Sinnar, Vinchur and Pimpalgaon Baswant; the MCP server provides them as a resource. The transcript goes into the box to be checked before asking, because a misheard quantity would change the answer. **Listen** reads the checked reply aloud with Sarvam Bulbul v4-flash, without the fact ids. It shows its price first: speech costs about 25 times a chat turn. Voice uses the same key.

## How we know it works

- **Repeatability on the real model** ([eval/RESULTS.md](eval/RESULTS.md)): 13 questions in English, Hindi and Marathi (a typo, a unit swap, a follow-up, a question the data can't answer), each run 4 times in a fresh conversation. On the current code all 52 runs pass, and no figure in the replies is flagged (447 verified against a fact). Cost ₹2.79, about ₹0.05 a turn, with 81% of prompt tokens served from cache. Every run is listed there, none deleted. Rerun: `python eval/run.py --k 4`.
- **A fix the eval found:** one reply said a yard at ₹1,700 "was higher than" Panvel at ₹2,250. Every figure in it was cited and correct, so the number check passed it. The comparison tool now states each such comparison itself, and the eval fails a reply that contradicts one; the tomato question was then rerun.
- **Two implementations** ([eval/DIFFERENTIAL.md](eval/DIFFERENTIAL.md)): a second agent wrote `checker/` from the specification and the CSVs alone, without seeing this code. On 684 real-data questions over all tools, the two agree on 681, across 7,832 compared numbers. The disagreements it found were four bugs in ours, now fixed with tests. The 3 left are one difference of definition (which district Kalyan belongs to). Rerun: `python scripts/differential.py` (needs pandas).

## Layout

- `src/mandi_desk/server.py`: the MCP server (tools, row resources). It runs on Streamable HTTP in compose and on stdio otherwise.
- `src/mandi_desk/rule.py`, `solver.py`: the truck plan. It is exact: it picks the best placement of the loads under the per-mandi limit, and gives the runner-up plan and how far each price can fall before the plan changes.
- `src/mandi_desk/chat.py`: the chat service, an MCP client on Token Factory. It names no tool: everything it knows comes from discovery.
- `src/mandi_desk/numbers.py`: the number check.
- `src/mandi_desk/cards.py`, `sheets.py`: what the page draws and what the Excel file holds, described by the server so the page stays generic.
- `src/mandi_desk/speech.py`: voice (Saaras v4 and Bulbul v4-flash).
- `src/mandi_desk/agree.py`, `checker/`: the second implementation and the comparison.
- `eval/`: the repeatability run and the two-implementation comparison.
- `static/`: the page.
- `data/`: the CSVs and how they were fetched (`scripts/`).
- [DESIGN.md](DESIGN.md): the design note. [transcripts/](transcripts/README.md): the coding-agent sessions, with an index of the decisions; `scripts/scrub_transcripts.py` removes credentials and personal details from them.
