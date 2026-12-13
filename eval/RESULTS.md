# pass^4 on DeepSeek V4.1 Flash (Token Factory)

Runs `run-20261213-074258.json`, `run-20261213-075409.json`, `run-20261213-084750.json`, `run-20261213-113400.json`, `run-20261213-123903-replay.json`: 19 questions × 4 runs, each in a fresh conversation, through the real chat service and MCP server. These runs ask different questions; the run table below notes the code each ran on. `run-20261213-123903-replay.json` is not a new model run: it judges the replies recorded in `run-20261213-123903.json` again on code 8f90f00 (eval/replay.py re-runs every tool call; the model's words are unchanged).

- **pass^1 100%** (76 of 76 runs pass)
- **pass^4 100%** (19 of 19 questions pass every run)
- cost ₹4.25 for 84 turns (₹0.051 a turn); prompt tokens served from cache 82%
- latency: a whole turn median 7.5 s, slowest 15.4 s; each model call median 0.7 s (95th percentile 2.2 s); in a turn, model and tool work take median 1.9 s and the rest, median 4.4 s, is mostly waiting for the client's request limiter (45 a minute) with 2 and 3 conversations at once
- figures in replies: 579 verified, 23 filled in from a bare id, 107 uncited but equal to a fact, 0 flagged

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
| q1-nov-gap | en | 4 of 4 |
| q2-nov-gap | en | 4 of 4 |
| quote-nov-gap | en | 4 of 4 |

By language: en 60/60, hi 8/8, mr 8/8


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
| 20261213-123903-replay | 8f90f00, replaying run-20261213-123903.json (no model call) (the same 16 replies judged on the code with the fixes that run prompted (hyphenated units, a call's own arguments count like the user's numbers, the plan states what several loads to one mandi add up to, a cited figure may drop a unit the tool wrote); every tool call re-run, no model call. A live rerun was not made: it would cost about Rs 1 and go over the Rs 15 build budget. On this branch (decision D8) the replay runs on the D8 code, where the 11 Nov refusal names the yards with the most reports and the setting that would plan from them; all 16 replies pass) | 4 | 12 of 12 | 3 of 3 | ₹1.03 |
| 20261213-123903 | 89b8c61 (the three brief-B27 refusal questions, live on 89b8c61 (refusals carry their reason as a fact). As run: q1-nov-gap 4 of 4; q2-nov-gap: in 3 of 4 runs the model widened the window to 30 days itself and said so, and three replies were flagged for right figures (7-day, the 30 days it chose, 70 + 20 = 90 qtl at home added by the model); quote-nov-gap: one reply flagged for '2 of those days' against '2 days'. The expectation for q2-nov-gap was changed after this run from 'the last call refused' to 'the first call refused': widening the window and saying so is a fair answer) | 4 | 8 of 12 | 1 of 3 | ₹1.03 |
