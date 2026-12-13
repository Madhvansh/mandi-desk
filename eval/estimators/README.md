# Why the plan does not forecast prices

The truck plan uses the latest price each mandi reported. This folder holds the test behind that choice.

- **The question:** does any way of estimating tomorrow's price make the plan earn more than "latest"?
- **The split, fixed before any result was seen:** choose the best method on decision days from 8 Jun to 30 Sep 2026, then test it once on 1 Oct to 11 Dec 2026.
- **The field:** "latest" and 26 others: 19 price estimators (medians, averages, weighted averages, a Kalman filter, two learned models) and 7 decision rules (such as "go only if it won on 3 days"), on every origin in Nashik district with enough days, for onion, tomato and potato.
- **The result:** the method chosen on June to September (a weighted average) beat "latest" on October to December by ₹1.91 a quintal. The 95% interval is −₹20.6 to +₹19.7 (bootstrap over blocks of 7 days). So "latest" stays, and the app shows its rule's own 60-day record instead of a forecast.

`results.json` holds every method's numbers (`primary_confirmatory` is the one test above). To rerun (2 to 5 minutes: 107 s is recorded in `results.json`, and a rerun on a busy laptop took 302 s) it needs numpy, pandas and scikit-learn as well as duckdb, which the app itself does not:

```
pip install numpy pandas scikit-learn
python eval/estimators/tournament.py --data data --out-json eval/estimators/results.json
```

The script was written by a second coding agent (session 03i in `transcripts/`). "SPEC" in its comments is the build specification it was given, and its first steps re-check that specification's row counts on the CSVs before any method is scored.
