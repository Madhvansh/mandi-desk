# pass^1 on DeepSeek V4.1 Flash (Token Factory)

Run `run-20261213-051218.json`: 13 questions × 1 runs, each in a fresh conversation, through the real chat service and MCP server.

- **pass^1 85%** (11 of 13 runs pass)
- **pass^1 85%** (11 of 13 questions pass every run)
- cost ₹0.89 for 14 turns (₹0.064 a turn); prompt tokens served from cache 70%
- latency per turn: median 2.3 s, slowest 5.3 s
- figures in replies: 115 verified, 2 filled in from a bare id, 20 uncited but equal to a fact, 3 flagged

| question | language | runs passed |
| --- | --- | --- |
| q1-en | en | 1 of 1 |
| q1-hi | hi | 1 of 1 |
| q2-en | en | 1 of 1 |
| q2-hi | hi | 1 of 1 |
| q2-typo | en | 1 of 1 |
| q2-mr | mr | 0 of 1 |
| q2-strict | en | 1 of 1 |
| q3-en | en | 1 of 1 |
| quote-trip | en | 1 of 1 |
| q3-mr | mr | 1 of 1 |
| q2-follow | en | 1 of 1 |
| quote-perqtl | en | 0 of 1 |
| compare-tomato | en | 1 of 1 |

By language: en 8/9, hi 2/2, mr 1/2

## Failed runs

- q2-mr #0: number check: [['mismatch', '[A53] is Track record (full plan): days it beat selling everything at home by more than ₹10/qtl (5 days), not a rupee amount']]
- quote-perqtl #0: number check: [['entity', 'cited fact is about Lasalgaon, but this clause names Lasalgaon(Vinchur)'], ['entity', 'cited fact is about Lasalgaon, but this clause names Lasalgaon(Vinchur)']]
