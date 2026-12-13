# Mandi desk: details

The README keeps to what the brief asks for. This page holds the rest: how each answer can be checked, voice, the evidence that it works, and where the code is.

## How to check an answer

- **Live check:** every figure in a reply carries a fact id such as `[A3]`, meaning fact 3 of tool call A. Before the reply is shown, the service matches each figure to the tool's facts. A verified figure shows green and links to its row; a figure that is not among the facts shows red. It also reads the words around a loss: "₹3.39 a quintal more than home" for a loss of ₹3.39 shows red, in English, Hindi or Marathi, and so does a minus sign on a gain.
- **Receipt:** under each reply you get the tool call and its arguments, the rule applied, the assumptions, what was left out and why, and the CSV line numbers with a `sed` command to print them.
- **Card:** beside the reply, the tool's own answer as a table (the trucks, or each day of a quote), with the track record drawn day by day. Every number on a card is a tool fact, so it can't carry a model's mistake. A truck plan also gives a message for the drivers to copy or open in WhatsApp.
- **Excel download:** its formulas point at the source rows. Change the truck cost on the Inputs sheet and the plan total recomputes in the spreadsheet itself.
- **Second implementation:** `checker/` recomputes each answer separately, in pandas, from the same inputs. When pandas is installed, the receipt shows whether the two agree.

## Voice

The manager can speak the question in Marathi, Hindi or English (the microphone button), using Sarvam Saaras v4. The recogniser is biased toward the yard names people say around Nashik, such as Sinnar, Vinchur and Pimpalgaon Baswant; the MCP server provides them as a resource. The transcript goes into the box to be checked before asking, because a misheard quantity would change the answer. **Listen** reads the checked reply aloud with Sarvam Bulbul v4-flash, without the fact ids. It shows its price first: speech costs about 25 times a chat turn. Voice uses the same key.

## How we know it works

- **Repeatability on the real model** ([eval/RESULTS.md](../eval/RESULTS.md)): 15 questions in English, Hindi and Marathi (a typo, a unit swap, a follow-up, a variety the yard did not report that day, a question the data can't answer), each run 4 times in a fresh conversation. On the current code all 60 runs pass, and no figure in the replies is flagged (472 verified against a fact). Cost ₹2.98, about ₹0.05 a turn, with 82% of prompt tokens served from cache. Every run is listed there, none deleted. Rerun: `python eval/run.py --k 4`.
- **A fix the eval found:** one reply said a yard at ₹1,700 "was higher than" Panvel at ₹2,250. Every figure in it was cited and correct, so the number check passed it. The comparison tool now states each such comparison itself, and the eval fails a reply that contradicts one; the tomato question was then rerun. The same kind of slip was closed for a variety a yard did not report that day: asked for summer (Unhali) onion on a day Lasalgaon reported only Red, the tool now states the absence as a fact (0 rows), so ₹2,300 cannot be passed off as Unhali.
- **Two implementations** ([eval/DIFFERENTIAL.md](../eval/DIFFERENTIAL.md)): a second agent wrote `checker/` from the specification and the CSVs alone, without seeing this code. On 684 real-data questions over all tools, the two agree on 681, across 7,832 compared numbers. The disagreements it found were four bugs in ours, now fixed with tests. The 3 left are one difference of definition (which district Kalyan belongs to). Rerun: `python scripts/differential.py` (needs pandas).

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
- [DESIGN.md](../DESIGN.md): the design note. [transcripts/](../transcripts/README.md): the coding-agent sessions, with an index of the decisions; `scripts/scrub_transcripts.py` removes credentials and personal details from them.
