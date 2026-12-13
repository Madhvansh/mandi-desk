# pass^4 on DeepSeek V4.1 Flash (Token Factory)

Run `run-20261213-051445.json`: 13 questions × 4 runs, each in a fresh conversation, through the real chat service and MCP server.

- **pass^1 94%** (49 of 52 runs pass)
- **pass^4 77%** (10 of 13 questions pass every run)
- cost ₹2.94 for 56 turns (₹0.052 a turn); prompt tokens served from cache 80%
- latency per turn: median 2.7 s, slowest 7.8 s
- figures in replies: 488 verified, 15 filled in from a bare id, 89 uncited but equal to a fact, 4 flagged

| question | language | runs passed |
| --- | --- | --- |
| q1-en | en | 4 of 4 |
| q1-hi | hi | 4 of 4 |
| q2-en | en | 4 of 4 |
| q2-hi | hi | 4 of 4 |
| q2-mr | mr | 4 of 4 |
| q2-typo | en | 3 of 4 |
| q2-strict | en | 3 of 4 |
| q2-follow | en | 4 of 4 |
| q3-en | en | 4 of 4 |
| q3-mr | mr | 4 of 4 |
| quote-trip | en | 3 of 4 |
| quote-perqtl | en | 4 of 4 |
| compare-tomato | en | 4 of 4 |

By language: en 33/36, hi 8/8, mr 8/8

## Failed runs

- q2-typo #0: number check: [['stray', 'not from the data']]
- q2-strict #2: number check: [['stray', 'not from the data']]
- quote-trip #2: number check: [['stray', 'not from the data']]
