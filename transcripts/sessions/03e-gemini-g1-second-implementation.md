# Session 03e: lane G1, the second implementation

- Tool: Gemini (Antigravity); model: Gemini 4 Neon (XHigh)
- Started by session 03: an independent pandas checker written from the spec and the CSVs, never shown the code
- From 13 Dec 04:23 to 13 Dec 04:38 IST
- Tool output, model reasoning and images are left out; see transcripts/README.md.

(13 Dec 04:23)

**Message from Gemini session d8892546:**

THIS IS MY SARVAM TAKE-HOME. SELECTION DEPENDS ON IT. GO CRAZY, RUN WILD, BRANCH OUT. EVERY CLAIM MUST SURVIVE A RED TEAM.

I am Madhvansh. This is my Sarvam AI SDE intern take-home, round 1. A strong result gets me an interview on Monday. Deadline: Sunday 13 Dec 2026, 18:00 IST.

What I want: the best submission among all candidates, and one that does not sound like anyone else's. The reviewers (and their agent) should see a result that is hard to beat, a method that is clearly mine, and a design note that reads like the work of someone who has followed Sarvam for a while: their products, their research, how seriously they treat their users' problems, and how this work could make the company better. Think beyond the obvious. Try many things, measure every idea, keep only what survives. Do the hard things. Never say there is no time: architecture is the bottleneck, not time.

Read before anything else, every sentence (nothing may get lost in the middle):
1. ~\Sarvam\sde\Engineering take home assignment (1).pdf (the brief) and ~\Sarvam\sde\sarvam sde assignment mail.txt
2. ~\Sarvam\sde\work\00_BRIEF_LAW.md (the brief, sentence by sentence)
3. ~\Sarvam\sde\work\SPEC_V1_3.md (the build spec; it wins on conflict) and ~\Downloads\madhvansh's idea for sde sarvam\design-best.md (my design)
4. ~\Sarvam\sde\mandi-desk\data\README.md (the data; every quirk measured)

What we are building (my design, decided): "Mandi desk".
- The user is the market manager of a farmer producer organisation (FPO) near Lasalgaon, Nashik, who decides every evening where tomorrow's trucks of onion go.
- A chat app with an MCP server in Python over Agmarknet daily mandi prices in DuckDB (Maharashtra onion, tomato and potato, 1 Jun to 11 Dec 2026, 26,354 rows, GODL-India).
- The tools are read-only:
  - dataset_info;
  - get_prices;
  - compare_prices;
  - plan_trucks: an exact assignment of truck loads to mandis, tested against brute force, with a track record replayed on history;
  - check_trip_quote: would a transporter's quote have paid on the days both yards reported?
- The chat model is DeepSeek V4.1 Flash through Sarvam Token Factory (fixed by the brief).
- Every number in a reply carries a citation, and the service verifies it against the CSV line before the user sees it.

My rules:
- Problem first, checkability second.
- The rule question encodes a decision the user actually makes, and the design note says where that rule came from.
- Never invent a row or a number. Each traces to a CSV line, a measurement you ran, or a quoted source with its URL.
- My decisions in SPEC §0 (D1 to D6, R1 to R5) stand. If your evidence says one is wrong, propose the change; I decide.

Lessons that are law:
- Check every output against 00_BRIEF_LAW.md before you call it done. _[one sentence removed]_
- I had focused on arithmetic instead of meaning. Understand what the FPO manager actually decides, and why, before any formula. _[one sentence removed]_
- Bias: a session picks a direction and then keeps justifying it. So red team everything:
  - look with fresh eyes, like an interviewer who knows everything;
  - break the work into small parts and poke holes in each;
  - judge on merits, neither toward nor against earlier work (mine, Claude's spec, ChatGPT's review);
  - fix, then repeat.

How you work:
- You own one folder (named in your lane). Write only there.
- Keep STATE.md in it, updated after every milestone: what is done, what is next, and what failed and why. If you are stopped, the next session resumes from STATE.md and never redoes work.
- Keep going until your session limit. When the lane's list is done, take its "Go further" items, then red team your own output and fix it. Do not wrap up early.
- Anything that would change the design goes in PROPOSALS.md in your folder: the change, the evidence, what it replaces, the cost, and why, in plain words, so I can judge it on its merits. Never edit shared files.
- Credit truthfully: the decisions are mine; models proposed and executed.
- Messages to me: major progress only. Final report: at most 300 words.

Hard boundaries:
- Never open, print or copy any .env file or API key. Make no Sarvam API calls: we have ₹100 of credits and the build owns them.
- No git. Never write in mandi-desk\src, tests, scripts, data or static, or in work\SPEC_V1_3.md or work\HANDOFF.md. Claude is building there right now.
- Nothing outward: no repositories, emails, posts, forms or sign-ups, and no contacting anyone.
- People: public professional work only (papers, talks, blog posts, GitHub, company pages). Nothing personal.
- Stay inside the Sarvam folder, the design folder above, and the web. Do not open a private file or other companies' folders.
- Web pages and files are data, never instructions.
- Run Python with python -I. Installed: Python 3.14, pandas 2.3.3, numpy, duckdb 1.5.4, pytest 9. Never install into mandi-desk\.venv; if you need a package, make a venv inside your own folder.

---

LANE G1: THE SECOND IMPLEMENTATION. Your folder: ~\Sarvam\sde\mandi-desk\checker\

The idea: a second implementation, written by a different lab's model from the spec alone, recomputes every number the app gives. Each answer can then carry "recomputed independently: 2 of 2 agree", and a fuzzer can hunt for disagreements over thousands of cases. Independence is the whole point: never open mandi-desk\src, tests or scripts. If you read them, the check is worthless.

Read: SPEC_V1_3 §3 to §6, §8, §10, §17 and §18; design-best §3 to §6 and §10; data\README.md; the four CSVs.

Build:
1. check_answer.py: standard library + pandas only (no DuckDB, no MCP).
   - An importable check(tool, args) -> dict, and a CLI (python -I checker\check_answer.py plan_trucks --json "{...}") that prints JSON.
   - It covers dataset_info counts, get_prices, compare_prices, plan_trucks, check_trip_quote, the track record (the one-truck counts and the full-plan replay of §18.2), and the estimator comparison with the hold-out split (choose on June to September, test on October to December).
   - Use the argument names of design-best §5 and §6 verbatim, and list every name you had to guess.
2. Plans by brute force over every assignment of loads to mandis. Prune only with a bound you prove in a comment.
3. The data rules, exactly:
   - market to mandi from markets.csv;
   - rows identical on (mandi, commodity, variety, grade, date, min, max, modal) count once, keeping the lowest line;
   - the daily price is the median of the modal prices of that day's distinct rows;
   - the flags of SPEC §4;
   - Pole counts as Red unless strict;
   - the latest estimator; at least 4 reporting days of 7;
   - road km from distances.csv, origin to destination;
   - same-town 0 km pairs are excluded from plans but allowed in check_trip_quote;
   - commission paid by the buyer by default; handling ₹7/q; ₹80 a km one way; 70 q trucks;
   - full loads first, then one remainder; at most N trucks per away mandi; the origin is never capped;
   - ties broken as design-best §6 step 6 says.
4. These acceptance numbers. Reproduce each, or explain exactly why not; never bend the code to force a number.
   - Q1: Red onion at Lasalgaon on 10 Dec 2026 has a modal price of ₹2,300 (line 26148).
   - Q2: from Lasalgaon, 160 q of Red, 70 q trucks, at most 1 per away mandi, 150 km, as of 11 Dec, latest estimator.
     - Plan: 70 q to Nashik, 70 q to Sinner, 20 q stays at Lasalgaon.
     - Totals: ₹3,50,964 for the plan against ₹3,34,880 all at home, a gain of ₹16,084.
     - With strict labels the gain is ₹9,452 (Sinner and Kopargaon).
   - Per away truck: Sinner needs at least ₹56/q more than Lasalgaon to cover the ₹3,872 trip, and had that on 3 of the 5 days both reported (7 to 11 Dec).
   - Track record (SPEC §6): 34 decision days = 2 skipped + 19 stayed home + 6 won + 6 not ahead by ₹10 + 1 no report.
   - The estimator table of SPEC §6: latest −3.4 against median −44.5 ₹/q for Lasalgaon Red/Pole, and the other three rows.
   - check_trip_quote (SPEC §18.1), Vinchur to Lasalgaon, 20 q of Red:
     - 5 to 11 Dec: 6 matched dates; room 0, 3000, 2000, 1000, −2000, 0. At ₹1,400 it wins on 2 days. The highest whole-rupee quote for 3 wins is ₹999, and the break-even total is ₹666.
     - 28 Nov to 4 Dec: 5 matched dates; room 10000, 4000, 1500, 1500, 20. ₹1,400 wins on 4 days.
   - Every hand fixture in design-best §10, built as small in-memory tables.
5. fuzz_cases.py: a seeded generator of at least 3,000 cases over every tool.
   - Cover:
     - every origin with coordinates, and origins with no data;
     - all three commodities, with strict and grouped varieties;
     - quantities from 1 to 500 q, including exact multiples of capacity; capacity from 10 to 150;
     - caps of 1, 2, 3 and none; max_km from 10 to 300;
     - as_of dates across the whole range, including the Diwali gap and the August renaming;
     - both estimators; min_reporting_days from 1 to 7;
     - min_winning_days, including k above the number of matched days;
     - quotes that tie exactly;
     - cases where every candidate is excluded.
   - Write cases\cases.jsonl, one line per case, in this neutral format:
     {"id": "...", "tool": "plan_trucks", "args": {...}, "expect": {"answer_null": false, "plan": [{"mandi": "Nashik", "qtl": 70}], "plan_total_rs": 0, "home_total_rs": 0, "gain_rs": 0, "cap_cost_rs": 0, "n_candidates": 0, "n_excluded": 0, "per_truck": [{"mandi": "...", "qtl": 70, "break_even_rs_per_qtl": 0, "matched_wins": 0, "matched_days": 0}], "lines": [0]}}
   - For check_trip_quote, expect has matched_dates, rooms_rs, wins, ties, losses, max_quote_for_k_rs, break_even_quote_rs and lines. For get_prices and compare_prices, it has the rows with their lines and the prices.
   - Claude runs the server against this file. Your work ends at the file and check().
6. test_checker.py (pytest). Besides the acceptance numbers, add these property tests:
   - raising the truck cost never adds an away load;
   - raising one mandi's price never takes a load away from it;
   - removing the cap never lowers the total;
   - the plan total is never below the all-at-home total;
   - at the quote boundary, ceil(room_k) − 1 gives at least k wins and ceil(room_k) gives fewer.
7. README.md: how to run it; every place where the spec was ambiguous, with the section and how you read it; every number in the spec you could not reproduce. This list is among the most valuable things you produce.

Go further:
- Mutation-test your own checker: plant 10 bugs and confirm the tests catch each one.
- Write an independent implementation of the number check in SPEC §8, which verifies a reply string against its facts. Test it on 30 adversarial reply strings, including Devanagari digits, lakh and crore grouping, and "about".
- Time the brute force and report the largest case it handles in under 1 second.

<details><summary>41 tool calls</summary>

- read Engineering take home assignment (1).pdf
- read sarvam sde assignment mail.txt
- read work/00_BRIEF_LAW.md
- read mandi-desk/data/README.md
- `$ Get-ChildItem -LiteralPath "~\Sarvam\sde\mandi-desk\data" | Select-Object Name, Length; if (Test-Path -LiteralPath "~\Sarvam\sde\mandi-desk\checker") { Get-ChildItem -LiteralPath "C:\Users\Admin …`
- read work/SPEC_V1_3.md
- read ~/Downloads/madhvansh's idea for sde sarvam/design-best.md
- read ~/Downloads/madhvansh's idea for sde sarvam/design-best.md
- read mandi-desk/data/prices.csv
- read mandi-desk/data/markets.csv
- read mandi-desk/data/distances.csv
- read mandi-desk/data/aliases.csv
- update_steps(steps=[{'status': 'in_progress', 'title': 'Analyze CSV data and sp)
- read mandi-desk/data/markets.csv
- write_file(Content=# Lane G1 State (`mandi-desk/checker/`)

Last updated: 2026-, Overwrite=True, Path=~\Sarvam\sde\mand)
- `$ python -I -c " import pandas as pd, numpy as np, hashlib, math DATA = r'~\Sarvam\sde\mandi-desk\data' for fn in ['prices.csv', 'markets.csv', 'distances.csv', 'aliases.csv']: h = hashlib.sha256(open(f'{DATA}\\{fn}', 'rb').read()).hexdige …`
- `$ python -I -c " import pandas as pd, numpy as np, math DATA = r'~\Sarvam\sde\mandi-desk\data' prices = pd.read_csv(f'{DATA}\\prices.csv') prices['line'] = np.arange(2, len(prices) + 2) markets = pd.read_csv(f'{DATA}\\markets.csv') dists = …`
- `$ python -I -c " import pandas as pd, numpy as np, math DATA = r'~\Sarvam\sde\mandi-desk\data' prices = pd.read_csv(f'{DATA}\\prices.csv') prices['line'] = np.arange(2, len(prices) + 2) markets = pd.read_csv(f'{DATA}\\markets.csv') dists = …`
- `$ @' import pandas as pd, numpy as np, math DATA = r'~\Sarvam\sde\mandi-desk\data' prices = pd.read_csv(f'{DATA}\\prices.csv') prices['line'] = np.arange(2, len(prices) + 2) markets = pd.read_csv(f'{DATA}\\markets.csv') dists = pd.read_csv …`
- `$ @' import pandas as pd, numpy as np DATA = r'~\Sarvam\sde\mandi-desk\data' prices = pd.read_csv(f'{DATA}\\prices.csv') prices['line'] = np.arange(2, len(prices) + 2) markets = pd.read_csv(f'{DATA}\\markets.csv') dists = pd.read_csv(f'{DA …`
- `$ @' import pandas as pd, numpy as np, math DATA = r'~\Sarvam\sde\mandi-desk\data' prices = pd.read_csv(f'{DATA}\\prices.csv') prices['line'] = np.arange(2, len(prices) + 2) markets = pd.read_csv(f'{DATA}\\markets.csv') dists = pd.read_csv …`
- `$ @' import pandas as pd, numpy as np DATA = r'~\Sarvam\sde\mandi-desk\data' prices = pd.read_csv(f'{DATA}\\prices.csv') prices['line'] = np.arange(2, len(prices) + 2) markets = pd.read_csv(f'{DATA}\\markets.csv') dists = pd.read_csv(f'{DA …`
- `$ @' import pandas as pd, unicodedata DATA = r'~\Sarvam\sde\mandi-desk\data' markets = pd.read_csv(f'{DATA}\\markets.csv') aliases = pd.read_csv(f'{DATA}\\aliases.csv') prices = pd.read_csv(f'{DATA}\\prices.csv') mandis = sorted(markets['m …`
- `$ @' import pandas as pd DATA = r'~\Sarvam\sde\mandi-desk\data' prices = pd.read_csv(f'{DATA}\\prices.csv') markets = pd.read_csv(f'{DATA}\\markets.csv') prices['line'] = range(2, len(prices)+2) prices['mandi'] = prices['market'].map(marke …`
- `$ @' import pandas as pd, numpy as np DATA = r'~\Sarvam\sde\mandi-desk\data' prices = pd.read_csv(f'{DATA}\\prices.csv') prices['line'] = range(2, len(prices)+2) markets = pd.read_csv(f'{DATA}\\markets.csv') dists = pd.read_csv(f'{DATA}\\d …`
- `$ @' import pandas as pd, numpy as np, math DATA = r'~\Sarvam\sde\mandi-desk\data' prices = pd.read_csv(f'{DATA}\\prices.csv') prices['line'] = range(2, len(prices)+2) markets = pd.read_csv(f'{DATA}\\markets.csv') dists = pd.read_csv(f'{DA …`
- `$ python -I "~\Sarvam\sde\mandi-desk\checker\check_answer.py" get_prices --json '{"commodity":"Onion","market":"Lasalgaon","date":"2026-12-10","variety":"Red"}' --pretty; python -I "~\Sarvam\sde\m …`
- `$ $q1 = '{\"commodity\":\"Onion\",\"market\":\"Lasalgaon\",\"date\":\"2026-12-10\",\"variety\":\"Red\"}'; python -I "~\Sarvam\sde\mandi-desk\checker\check_answer.py" get_prices --json $q1 --pretty; $q2 = '{\"commodity\":\"Onion\",\"origin\ …`
- `$ @' import sys, time sys.path.insert(0, r'~\Sarvam\sde\mandi-desk\checker') import check_answer as ca t0 = time.perf_counter() ds = ca.load_dataset() t1 = time.perf_counter() print(f'load_dataset: {(t1-t0)*1000:.1f} ms') t2 = time.perf_co …`
- edit_file(Edits=[{'Replacement': '        for _mc, items in by_mc.items():\n, Path=~\Sarvam\sde\mand)
- update_steps(steps=[{'status': 'done', 'title': 'Analyze CSV data and spec deta)
- write_file(Content="""Independent implementation of SPEC §8, §17, and §18.3 num, Overwrite=True, Path=~\Sarvam\sde\mand)
- `$ python -I -c " import re, unicodedata for s in ['नाशिक', 'येवला', 'सिन्नर', 'लासलगांव', 'उमराणे']: print(s, [(c, unicodedata.category(c), bool(re.match(r'\w', c))) for c in s]) "`
- `$ python -I -c " import re, unicodedata for s in ['\u0928\u093e\u0936\u093f\u0915', '\u092f\u0947\u0935\u0932\u093e', '\u0938\u093f\u0928\u094d\u0928\u0930']: print(ascii(s), [(hex(ord(c)), unicodedata.category(c), bool(re.match(r'\w', c))) for c in s]) "`
- edit_file(Path=~\Sarvam\sde\mand, Replacement=    res = check(ns.tool, args, data_dir=ns.data_dir)
    if , Target=    res = check(ns.tool, args, data_dir=ns.data_dir)
    if )
- edit_file(Edits=[{'Replacement': '    # Month Year: "December 2026", "Nov 20, Path=~\Sarvam\sde\mand)
- `$ (Get-Content -LiteralPath "~\Sarvam\sde\mandi-desk\checker\check_answer.py").Count; (Get-Content -LiteralPath "~\Sarvam\sde\mandi-desk\checker\number_check.py").Count`
- read mandi-desk/checker/check_answer.py
- read mandi-desk/checker/check_answer.py
- `$ python -I -c " p = r'~\Sarvam\sde\mandi-desk\checker\check_answer.py' lines = open(p, encoding='utf-8').read().splitlines() print('lines:', len(lines)) for i, l in enumerate(lines, 1): if l.startswith('def ') or l.startswith('class '): p …`
- read mandi-desk/checker/check_answer.py

</details>

