# pass^4 on DeepSeek V4.1 Flash (Token Factory)

Run `run-20261213-062401.json`: 13 questions × 4 runs, each in a fresh conversation, through the real chat service and MCP server.

- **pass^1 94%** (49 of 52 runs pass)
- **pass^4 92%** (12 of 13 questions pass every run)
- cost ₹2.71 for 56 turns (₹0.048 a turn); prompt tokens served from cache 81%
- latency per turn: median 3.3 s, slowest 10.0 s
- figures in replies: 438 verified, 12 filled in from a bare id, 93 uncited but equal to a fact, 3 flagged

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
| quote-perqtl | en | 1 of 4 |
| compare-tomato | en | 4 of 4 |

By language: en 33/36, hi 8/8, mr 8/8

## Failed runs

- quote-perqtl #1: error: HTTP 429: {"error":{"message":"Rate limit exceeded","code":"rate_limit_exceeded_error","re; number check: [['stray', 'not from the data']]; reply lacks /\b(2|two)\b|\b2\s*(दिन|दिवस)/
- quote-perqtl #2: error: HTTP 429: {"error":{"message":"Rate limit exceeded","code":"rate_limit_exceeded_error","re; number check: [['stray', 'not from the data']]; reply lacks /\b(2|two)\b|\b2\s*(दिन|दिवस)/
- quote-perqtl #3: tool: called nothing; error: HTTP 429: {"error":{"message":"Rate limit exceeded","code":"rate_limit_exceeded_error","re; number check: [['stray', 'not from the data']]; reply lacks /\b(2|two)\b|\b2\s*(दिन|दिवस)/

## Every run so far (none deleted; each judged by today's scorer)

| run | code | k | runs passed | questions passing every run | cost |
| --- | --- | --- | --- | --- | --- |
| 20261213-051218 | before run.py recorded commits | 1 | 11 of 13 | 11 of 13 | ₹0.89 |
| 20261213-051445 | before run.py recorded commits | 4 | 49 of 52 | 10 of 13 | ₹2.94 |
| 20261213-062401 | 39e1b6f | 4 | 49 of 52 | 12 of 13 | ₹2.71 |
