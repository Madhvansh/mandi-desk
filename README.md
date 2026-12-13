# Mandi desk

A chat app for the market manager of a farmer producer organisation (FPO) near Lasalgaon, Nashik. Before the morning auction the manager decides where the day's onion trucks go: the home mandi or another yard in reach. Today they do this with Agmarknet price sheets and a calculator. Mandi desk answers from the same data, applies the manager's own rules, and shows where every number comes from.

[![Demo: the plan question, the tool call, and the check against the CSV (2 min 16 s)](docs/demo/poster.png)](docs/demo/mandi-desk-demo.mp4)

**[Watch the 2-minute demo](docs/demo/mandi-desk-demo.mp4)** (click, then "View raw" to play or download). Narration: an AI voice, Sarvam's Bulbul v4-flash. [Narration text](docs/DEMO_TRANSCRIPT.md).

- **Data:** Agmarknet daily prices for Maharashtra onion, tomato and potato, 1 Jun to 11 Dec 2026 (26,354 rows), plus road distances between 73 mandis around Nashik. See [data/README.md](data/README.md) for what was measured in it.
- **Model:** DeepSeek V4.1 Flash through Sarvam Token Factory.
- **Tools:** an MCP server with five read-only tools over a DuckDB copy of the CSVs.

## Run it

You need Docker (Compose v2.24 or later) and a Sarvam API key.

```
cp .env.example .env        # then put your key after SARVAM_API_KEY=
docker compose up --build
```

A key exported in your shell works too: `SARVAM_API_KEY=... docker compose up --build`.

Open **http://localhost:8080**. If that port is taken, run `MANDI_PORT=8090 docker compose up --build` and open port 8090.

Without Docker (Python 3.11+): `pip install -e ".[test]"`, then `python -m mandi_desk.app`. The chat service starts the MCP server itself over stdio.

## Run the tests

```
python -m pytest                                     # or: docker compose run --rm chat python -m pytest
```

The tests need no key and no network. `tests/test_rule.py` checks the truck rule on a small made-up input you can work out by hand (the arithmetic is in the test's docstring). `tests/test_tools.py` checks each tool's answer against known rows of the CSV. `tests/test_readme_examples.py` recomputes every figure in the examples below from the tools. `tests/test_brief_law.py` checks brief sentences mechanically: the chat service names no tool, never touches the data, and sends every tool result back to the model.

## Three questions to try

**1. A lookup.** *What did red onion fetch at Lasalgaon on 10 Dec 2026?*
The modal price was ₹2,300 a quintal, with a range of ₹700 to ₹2,880. This comes from line 26148 of `data/prices.csv`: `sed -n '26148p' data/prices.csv`.
Change the date to 10 Nov 2026 and the answer is no: Lasalgaon reported nothing from 5 to 12 Nov, around Diwali. The reply says so, gives its last and next report (4 and 13 Nov), and names the nearest yards that reported that day. To check the no against the data, the receipt gives a line to run:

```bash
grep -F -e ',APMC Lasalgaon,Onion,' -e ',Lasalgaon APMC,Onion,' data/prices.csv | grep -c -F -e ',2026-11-10,'
```

It counts Lasalgaon's onion rows on 10 Nov and prints 0; with `2026-11-04` it prints 2.

**2. A rule and a recommendation.** *I have 160 quintals of red onion at Lasalgaon and our trucks carry 70 quintals. At most one truck per mandi, within 150 km. Where should each truck go, and how much more do we make than selling everything at Lasalgaon?*

The plan:

| Truck | Load | Destination | Road distance |
| --- | --- | --- | --- |
| 1 | 70 qtl | Nashik | 56.8 km |
| 2 | 70 qtl | Sinner | 48.4 km |
| — | 20 qtl | Lasalgaon (sold at home) | — |

- **Money:** the plan is worth ₹3,50,964 against ₹3,34,880 for selling everything at Lasalgaon, so ₹16,084 more. The one-truck-per-mandi rule costs ₹2,828.
- **Defaults** (each one shown in the reply): truck ₹80 per km of road, one way; handling ₹7 a quintal; commission paid by the buyer; the latest price in the 7 days to 11 Dec; "Pole" onion counted as Red.
- **Scope:** the tool compares every mandi within 150 km that reported on at least 4 of those 7 days (21 here, each summarized from its own reports), and explains each one it left out.
- **Is the rule any good?** Not from Lasalgaon lately, and the reply says so beside the plan. The tool replays the same rule on the last 60 days, using only prices known the day before. The whole plan, replayed over 32 days, would have made ₹2,16,918 less than selling at home. (One full truck went out on 13 of 34 decision days and beat home by more than ₹10 a quintal on 6; averaged over the 31 days with a result, it made ₹3.39 a quintal less.) So read the plan as today's prices favouring Nashik and Sinner, and confirm the rate by phone before a truck leaves. The page draws each replayed day as a coloured cell.
- **Change the origin:** ask the same from Yeola. The trucks go to Nashik, Sinner and Kopargaon (₹36,484 more than selling at Yeola), and there the rule has paid: replayed over 13 days, the plan would have made ₹3,16,712 more.
- **Change the produce:** ask the same for tomato. This data has no tomato price for Lasalgaon, so selling there cannot be priced: every truck goes out (Shrirampur, Rahata, Sangamner, ₹1,27,218 in all), and the reply says there is no gain over home to report.

**3. A question the data can't answer.** *How many quintals of onion arrived at Lasalgaon yesterday?*
The data holds prices, not arrival quantities. Expected: no number. The app checks what the data covers, says arrivals are not in it, and offers Lasalgaon's onion prices for that day instead.

**A comparison across groups.** *Which mandis paid the most for red onion in November 2026?* By the median of each mandi's daily prices: Hingna ₹4,500 (20 days reported), Lasalgaon ₹4,400 (18 days), then Nagpur and Pimpalgaon Baswant at ₹4,250.

**And a transporter's quote.** *A transporter quotes ₹1,400 for the whole trip to take 20 quintals of red onion from Vinchur to Lasalgaon. Over 5 to 11 Dec 2026, on how many days would that trip have beaten selling at Vinchur?* On 2 of the 6 days both yards reported. The break-even quote over those days is ₹666.
Add a rule of your own: *what is the highest quote that wins on at least 4 of those days?* There is none. Lasalgaon paid more than Vinchur on only 3 of the 6 days, so even a free trip wins on 3, and the reply says so instead of offering a figure.

## How to check an answer

- **Live check:** the model cites a fact id such as `[A3]` (fact 3 of tool call A) beside the figures it uses. Before the reply is shown, the service checks every figure in it, cited or not, against the tool's facts. Green links to its row; red means the facts do not support it, or the words contradict it (a loss described as a gain).
- **Receipt, card and Excel:** under each reply, the tool call and its arguments, the rule, the assumptions, what was left out, and the CSV line numbers with a `sed` command to print them; the tool's own answer as a table; and a workbook whose formulas point at the source rows.

## More

- [docs/DETAILS.md](docs/DETAILS.md): each check in full; voice in Marathi, Hindi or English (Sarvam Saaras v4 and Bulbul v4-flash); how we know it works (20 questions asked 4 times each on the real model: 76 of 80 runs passed live, and the same replies pass 79 of 80 on the final code, after the false alarms that run found were fixed; a second implementation agrees on 1,347 of 1,350 real-data questions); and the code layout.
- [DESIGN.md](DESIGN.md): the design note. [transcripts/](transcripts/README.md): the coding-agent sessions, with an index of the decisions.
- **Demo recording** ([docs/demo/mandi-desk-demo.mp4](docs/demo/mandi-desk-demo.mp4), also sent with the submission): this app answering question 2, the tool call and its result, and the answer checked against the CSV. The narration is an AI voice, Sarvam's Bulbul v4-flash, the same text-to-speech model the app uses for its Listen button. The narration text is in [docs/DEMO_TRANSCRIPT.md](docs/DEMO_TRANSCRIPT.md).
