# pass^4 on DeepSeek V4.1 Flash (Token Factory)

Runs `run-20261213-074258.json`, `run-20261213-075409.json`, `run-20261213-084750.json`, `run-20261213-113400.json`: 16 questions × 4 runs, each in a fresh conversation, through the real chat service and MCP server. These runs ask different questions; the run table below notes the code each ran on.

- **pass^1 100%** (64 of 64 runs pass)
- **pass^4 100%** (16 of 16 questions pass every run)
- cost ₹3.22 for 68 turns (₹0.047 a turn); prompt tokens served from cache 82%
- latency: a whole turn median 7.7 s, slowest 9.4 s; each model call median 0.7 s (95th percentile 2.0 s); in a turn, model and tool work take median 2.4 s and the rest, median 4.7 s, is mostly waiting for the client's request limiter (45 a minute) with 2 and 3 conversations at once
- figures in replies: 524 verified, 22 filled in from a bare id, 90 uncited but equal to a fact, 0 flagged

| question | language | runs passed |
| --- | --- | --- |
| q1-en | en | 4 of 4 |
| q1-hi | hi | 4 of 4 |
| q2-en | en | 4 of 4 |
| q2-hi | hi | 4 of 4 |
| q2-mr | mr | 4 of 4 |
| q2-typo | en | 4 of 4 |
| q2-strict | en | 4 of 4 |
| q2-follow | en | 4 of 4 |
| q3-en | en | 4 of 4 |
| q3-mr | mr | 4 of 4 |
| quote-trip | en | 4 of 4 |
| quote-perqtl | en | 4 of 4 |
| compare-tomato | en | 4 of 4 |
| q1-absent-unhali | en | 4 of 4 |
| q1-absent-red-oct | en | 4 of 4 |
| q2-tomato-nohome | en | 4 of 4 |

By language: en 48/48, hi 8/8, mr 8/8


## Every run so far (none deleted; each judged by today's scorer)

| run | code | k | runs passed | questions passing every run | cost |
| --- | --- | --- | --- | --- | --- |
| 20261213-051218 | before run.py recorded commits | 1 | 11 of 13 | 11 of 13 | ₹0.89 |
| 20261213-051445 | before run.py recorded commits | 4 | 49 of 52 | 10 of 13 | ₹2.94 |
| 20261213-062401 | 39e1b6f | 4 | 49 of 52 | 12 of 13 | ₹2.71 |
| 20261213-074258 | dee6fd8 (uncommitted changes) (started on 5c14756; the file records the commit at its end. The commits made during the run changed a card label and the startup message, which the model never sees. Later, f3b5391 changed only the comparison tool's answer and card, which none of these 12 questions calls, so this run also stands for f3b5391. The tomato question ran separately. The direction and minus rules added later to the number check (c0853c3) were replayed on these replies: no finding changed. get_prices changed later (0fccd9f) only when the asked variety is absent, which none of these questions asks; D8 (plan without a home price) changes only the path where home has no price, which none of these questions takes) | 4 | 48 of 48 | 12 of 12 | ₹2.65 |
| 20261213-075021 | e73ed00 (its run #1 wrote that Amrawati (Rs 1,700) was higher than Panvel (Rs 2,250); every figure checked out, so the number check passed it. The rule that fails it was added after this run, and the tool now states each comparison itself) | 4 | 3 of 4 | 0 of 1 | ₹0.14 |
| 20261213-075409 | f3b5391 (later commits (c0853c3 number check, 0fccd9f get_prices) do not touch this question's tool; the number check change was replayed on its replies with no finding changed; D8 (plan without a home price) changes only the path where home has no price, which none of these questions takes) | 4 | 4 of 4 | 1 of 1 | ₹0.13 |
| 20261213-084750 | 0fccd9f (D8 (plan without a home price) changes only the path where home has no price, which none of these questions takes) | 4 | 8 of 8 | 2 of 2 | ₹0.19 |
| 20261213-113400 | 48e1ae9 (D8 branch (48e1ae9): README question 2 with tomato instead of red onion; Lasalgaon trades no tomato, so the plan has no home row. The judge then could not expect an absent gain (expected None read as a mismatch); fixed in score.py and rescored, replies unchanged) | 4 | 4 of 4 | 1 of 1 | ₹0.24 |
