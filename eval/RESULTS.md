# pass^4 on DeepSeek V4.1 Flash (Token Factory)

Run `run-20261213-152855-replay.json`: 20 questions × 4 runs, each in a fresh conversation, through the real chat service and MCP server. `run-20261213-152855-replay.json` is not a new model run: it judges the replies recorded in `run-20261213-152855.json` again on code cc82507 (eval/replay.py re-runs every tool call; the model's words are unchanged).

- **Live: 76 of 80 runs passed** (16 of 20 questions passed every run). The same recorded replies pass 79 of 80 on the final code, after the false alarms the live run found were fixed (a replay, not a new model run).
- **pass^1 99%** (79 of 80 runs pass)
- **pass^4 95%** (19 of 20 questions pass every run)
- cost ₹4.46 for 88 turns (₹0.051 a turn); prompt tokens served from cache 80%
- latency: a whole turn median 7.9 s, slowest 14.4 s; each model call median 0.8 s (95th percentile 1.9 s); in a turn, model and tool work take median 2.4 s and the rest, median 5.3 s, is mostly waiting for the client's request limiter (45 a minute) with 3 conversations at once
- figures in replies: 542 verified, 21 filled in from a bare id, 98 uncited but equal to a fact, 1 flagged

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
| q2-nov-gap | en | 3 of 4 |
| quote-nov-gap | en | 4 of 4 |
| quote-rules-none | en | 4 of 4 |

By language: en 63/64, hi 8/8, mr 8/8

## Failed runs

- q2-nov-gap #2: number check: [['stray', 'not from the data']]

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
| 20261213-123903-replay | fc1a2c4, replaying run-20261213-123903.json (no model call) (the same 16 replies judged on the code with the fixes that run prompted (hyphenated units, a call's own arguments count like the user's numbers, the plan states what several loads to one mandi add up to, a cited figure may drop a unit the tool wrote); every tool call re-run, no model call. A live rerun was not made: it would cost about Rs 1 and go over the Rs 15 build budget. On this branch (decision D8) the replay runs on the D8 code, where the 11 Nov refusal names the yards with the most reports and the setting that would plan from them; all 16 replies pass) | 4 | 12 of 12 | 3 of 3 | ₹1.03 |
| 20261213-123903 | 89b8c61 (the three brief-B27 refusal questions, live on 89b8c61 (refusals carry their reason as a fact). As run: q1-nov-gap 4 of 4; q2-nov-gap: in 3 of 4 runs the model widened the window to 30 days itself and said so, and three replies were flagged for right figures (7-day, the 30 days it chose, 70 + 20 = 90 qtl at home added by the model); quote-nov-gap: one reply flagged for '2 of those days' against '2 days'. The expectation for q2-nov-gap was changed after this run from 'the last call refused' to 'the first call refused': widening the window and saying so is a fair answer) | 4 | 8 of 12 | 1 of 3 | ₹1.03 |
| 20261213-152855-replay | cc82507, replaying run-20261213-152855.json (no model call) (the same 88 replies judged on the code with the fixes that run prompted (the Hindi spellings, the manager's own figure, and a comma inside a figure no longer ending a clause, which also closed a hole in the mandi check); every tool call re-run, no model call. The run left failing is the 140-quintal lot the model added up itself, which the check flags by design) | 4 | 79 of 80 | 19 of 20 | ₹4.46 |
| 20261213-152855 | 1ee3ab5 (all 20 questions live, including a new one with two rules of which one cannot be met. The 4 runs that failed were right answers the number check marked red: a Hindi reply that spelt Nashik as नासिक, a sentence about Kamthi read as naming only Panvel, because the clause was cut at the comma inside ₹2,350, the manager's own ₹1,400 beside a cited refusal, and a 140-quintal lot the model worked out itself) | 4 | 76 of 80 | 16 of 20 | ₹4.46 |
| 20261213-153305 | 3dd7078 (an experiment that was not merged: the reply instructions rewritten to put the decision first in four sentences (branch answer-voice). It did worse than the instructions in use on the same questions at the same time (run 20261213-152855), and twice left out that the variety asked for was not reported, so the instructions were left as they were) | 4 | 74 of 80 | 15 of 20 | ₹4.75 |
