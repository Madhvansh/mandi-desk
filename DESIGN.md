# Design decisions

The user is the market manager of a farmer producer organisation near Lasalgaon. Before the 9.30am auction they decide where the day's trucks go, with a price sheet and a calculator.

## 1. The database: DuckDB, inside the MCP server, read-only

- **The question it fits:** "Where should each truck go tomorrow?" For every mandi in reach I need the latest price it reported in the 7 days before, and on how many of those days it reported. Mandis skip days, so this is a calendar joined to the mandis with a trailing window: one statement in DuckDB (`ESTIMATE_SQL` in `rule.py`). Over 60 days the same statement gives the track record.
- **What led me to it:** the manager's data is a spreadsheet. DuckDB reads the CSV as it is, so every price keeps its line number, and any figure in an answer can be checked with `sed -n '26278p' data/prices.csv`.
- **Trade-off:** the CSV stays the source of truth. The database is rebuilt from it at start and serves one read-only process: right for one desk, not for many writers.

## 2. One other choice: the tool applies the rule, the model never does the sums

- **What I chose:** the model picks the tool and writes the reply. The tool solves the truck plan exactly and returns each number as a fact with an id. I ask the model to cite the id beside each figure. The chat service checks every figure in the reply, cited or not, against the tool's facts before showing it, and marks red any figure the facts do not support.
- **What led me to it:** the rule comes in the manager's question: a truck carries a fixed load, and at most one truck goes to a mandi, so that one bad sale cannot take the whole lot. The rule is my choice; the risk behind it is real: in 2025 one trader at Pimpalgaon owed 284 farmers ₹2.5 crore for three months. Filling the best mandis first gets it wrong: on my small test input that earns ₹14,020 and the best plan ₹14,520 (`tests/test_solver.py`, checked against brute force). In early runs the model also counted days by itself and got them wrong.
- **Trade-off:** the plan handles equal full loads plus one part load, not mixed truck sizes. A sum the model adds up itself is marked even when it is right.

## 3. Left out on purpose: forecasting tomorrow's price

- The plan uses the latest reported price. I tested 26 other ways to estimate the price, choosing on June to September and scoring on October to December. The one chosen on June to September beat "latest" by ₹1.91 a quintal, with a 95% interval of −₹20.6 to +₹19.7: no evidence it helps (`eval/estimators/`).
- Instead each plan shows how its own rule did over the last 60 days: from Lasalgaon it would have made ₹2,16,918 less than selling at home; from Yeola, ₹3,16,712 more. A published price is a report, not a bid, so the manager confirms the rate by phone before booking.
