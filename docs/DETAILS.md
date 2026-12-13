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

- **Repeatability on the real model** ([eval/RESULTS.md](../eval/RESULTS.md)): 19 questions in English, Hindi and Marathi (a typo, a unit swap, a follow-up, a variety the yard did not report that day, a produce the home yard does not trade, a question the data can't answer, and three with a month changed so that the tool must say no), each run 4 times in a fresh conversation. On the current code all 76 runs pass, and no figure in the replies is flagged (579 verified against a fact). The 12 runs of the three refusal questions are judged on replay: live, 8 of 12 passed, every flag on a right figure, and the replies pass on the code with the fixes they prompted. `eval/replay.py` re-runs every tool call on today's code and reads the recorded words, with no model call. Cost ₹4.25, about ₹0.05 a turn, with 82% of prompt tokens served from cache. Every run is listed there, none deleted. Rerun: `python eval/run.py --k 4`.
- **A fix the eval found:** one reply said a yard at ₹1,700 "was higher than" Panvel at ₹2,250. Every figure in it was cited and correct, so the number check passed it. The comparison tool now states each such comparison itself, and the eval fails a reply that contradicts one; the tomato question was then rerun. The same kind of slip was closed for a variety a yard did not report that day: asked for summer (Unhali) onion on a day Lasalgaon reported only Red, the tool now states the absence as a fact (0 rows), so ₹2,300 cannot be passed off as Unhali.
- **When home has no price (decision D8):** changing one detail of question 2 often gives a home yard with no price: tomato at Lasalgaon, which trades only onion, or a day in the reporting gap around Diwali (Lasalgaon reported nothing from 5 to 12 Nov). The plan used to refuse. Now selling at home is simply not an option: every load goes to the mandis in reach that have a price, the reply says there is no gain over home and no track record to show, and a zero fact ("Rows of Tomato that Lasalgaon has in this data: 0") lets it say why. It never treats another mandi as home. If too few yards reported, the refusal names who reported most and the setting that would plan from them.
- **When the answer is no (brief B27):** changing one detail of an example often lands on what the data does not have: 10 Nov falls in a gap around Diwali (Lasalgaon reported nothing from 5 to 12 Nov), and Lasalgaon trades no tomato (with D8 that one becomes a plan without a home row). Live drills on the real model put red marks on four correct replies of this kind, because a refusal had no facts to cite. Now each refusal carries its reason as a fact in the tool's own words, and so does each note on the data: a figure cited to those words must appear in them, and a citation of them never has a number filled in. A refusal names the nearest yards that did report, nearest first, and when the yard last and next reported. The drills also found that the yards a refusal named changed from run to run: DuckDB returns grouped rows in a different order in each process. That order is now fixed.
- **Two implementations** ([eval/DIFFERENTIAL.md](../eval/DIFFERENTIAL.md)): a second agent wrote `checker/` from the specification and the CSVs alone, without seeing this code. On 774 real-data questions over all tools, the two agree on 771, across 8,890 compared numbers. The disagreements it found were four bugs in ours, now fixed with tests. The 3 left are one difference of definition (which district Kalyan belongs to). Decision D8 came later and was added to both by the same author, so on the 131 plans without a home price the two agree but are not independent. Rerun: `python scripts/differential.py` (needs pandas).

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
