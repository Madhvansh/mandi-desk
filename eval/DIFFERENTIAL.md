# Two implementations, one answer

`scripts/differential.py`, 2026-12-13: 1350 questions over the real data, each answered by this server's tools and by `checker/check_answer.py` (written separately from the spec and the CSVs, pandas, no DuckDB), from the same resolved inputs. Every headline number compared.

| tool | questions | answered | agree | disagree | errors | comparisons |
| --- | --- | --- | --- | --- | --- | --- |
| plan_trucks | 612 | 567 | 612 | 0 | 0 | 8140 |
| check_trip_quote | 684 | 646 | 684 | 0 | 0 | 6328 |
| compare_prices | 36 | 36 | 33 | 3 | 0 | 72 |
| get_prices | 18 | 13 | 18 | 0 | 0 | 18 |

Run time 140 s.

## What the comparison found (13 Dec 2026, first run: 549 of 684 agreed)

Bugs in this server's tools, now fixed, each with a regression test in `tests/test_tools.py`:

- **The one-truck track record ignored the manager's winning-days rule.** The full-plan replay applied it; the
  one-truck replay did not, so "Lasalgaon, at most one truck per mandi, only yards that won on 3 of 7 days"
  reported 6 wins where the rule would have sent no truck on any of those days.
- **A transporter's quote with no shared reporting day returned an empty answer** instead of saying so. In
  November Nashik reported only Unhali onion, so a Red-onion quote to Nashik cannot be tested; the tool now
  says exactly that.
- **The price-drop margin was in net terms although its label speaks of the price.** When the seller pays the
  4% commission, a price fall of Rs d cuts the net by Rs 0.96 d; the margin is now in price terms.

## A bug the comparison missed

- **Found by hand, not by the comparison (both sides agreed):** the quote tool published a "highest quote that
  meets all your rules" when no quote met them. Asked for
  at least 4 winning days and no loss overall on Vinchur to Lasalgaon, 5 to 11 Dec, it gave ₹666, the break-even
  figure, though Lasalgaon paid more on only 3 of the 6 days, so no quote wins 4. With the two yards reversed it
  gave a break-even quote of −₹667. Each rule is now feasible, impossible or short of matched days, and the
  combined figure exists only when every rule is feasible (`tests/test_quote_rules.py`).

Bugs in the comparison itself, also fixed: trucks were matched by mandi, which fails when several trucks go
to one mandi; and a quote's rules were compared one ceiling at a time, never together, so both implementations
agreed on every part while one published a combined figure that the parts ruled out. The comparison now holds
each rule's state, each ceiling and the combined figure, and "no figure" must match "no figure". The same
change found that the checker also returned a negative break-even quote.

## Differences of definition, not bugs

- **Kalyan's district.** Agmarknet published "Kalyan APMC" under Palghar until 1 Sep and "APMC Kalyan" under
  Thane afterwards. This server counts both under Thane, where Kalyan is (data/README.md); the checker uses
  each row's published district. Only district rankings in June to August differ.
- **Price-drop margin.** The checker's margin is the fall before a mandi drops out of the plan entirely; ours
  is the fall before the plan changes at all, which can be smaller when one load can move on its own. Brute
  force agrees with ours (`tests/test_solver.py`), so margins are compared only where the two coincide.

## Disagreements in this run

- `compare_prices` {"commodity": "Potato", "date_from": "2026-07-01", "date_to": "2026-07-31", "group_by": "district", "stat": "median", "limit": 10}: groups in order: ours ['Jalgaon', 'Sangli', 'Chandrapur', 'Solapur', 'Thane', 'Satara', 'Pune', 'Ahilyanagar', 'Akola', 'Chattrapati Sambhajinagar'], theirs ['Jalgaon', 'Sangli', 'Chandrapur', 'Solapur', 'Palghar', 'Satara', 'Pune', 'Ahilyanagar', 'Akola', 'Chattrapati Sambhajinagar']
- `compare_prices` {"commodity": "Potato", "date_from": "2026-07-01", "date_to": "2026-07-31", "group_by": "district", "stat": "mean", "limit": 10}: groups in order: ours ['Sangli', 'Jalgaon', 'Solapur', 'Chandrapur', 'Pune', 'Thane', 'Satara', 'Ahilyanagar', 'Chattrapati Sambhajinagar', 'Akola'], theirs ['Sangli', 'Jalgaon', 'Solapur', 'Chandrapur', 'Pune', 'Palghar', 'Satara', 'Ahilyanagar', 'Chattrapati Sambhajinagar', 'Akola']
- `compare_prices` {"commodity": "Potato", "date_from": "2026-07-01", "date_to": "2026-07-31", "group_by": "district", "stat": "max", "limit": 10}: groups in order: ours ['Jalgaon', 'Sangli', 'Ahilyanagar', 'Pune', 'Thane', 'Solapur', 'Chandrapur', 'Satara', 'Chattrapati Sambhajinagar', 'Nashik'], theirs ['Jalgaon', 'Sangli', 'Ahilyanagar', 'Palghar', 'Pune', 'Solapur', 'Chandrapur', 'Satara', 'Chattrapati Sambhajinagar', 'Nashik']
