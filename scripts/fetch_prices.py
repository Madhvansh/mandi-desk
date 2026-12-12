"""Fetch daily Agmarknet prices from data.gov.in (one-time, at build time; the app never calls it).

Resource: "Variety-wise Daily Market Prices Data of Commodity", id 35985678-0d79-46b4-9ed6-6f13308a1d24,
licence GODL-India. Fetches one state and a few commodities, one calendar day at a time
(filters[Arrival_Date]=DD/MM/YYYY; sorting on that field is a string sort, so it is not used),
with a checkpoint file per (day, commodity) so a rerun resumes. Never invents or repeats rows.

Usage:  DATA_GOV_IN_KEY=... python scripts/fetch_prices.py --from 2026-06-01 --to 2026-12-12
Writes: data/raw/<YYYY-MM-DD>_<Commodity>.json (checkpoints) and data/prices.csv.
The only changes to the source values: dates as ISO (YYYY-MM-DD) and surrounding whitespace
trimmed from text fields. Standard library only."""
import argparse, csv, datetime as dt, json, os, pathlib, sys, time, urllib.error, urllib.parse, urllib.request

RESOURCE = "35985678-0d79-46b4-9ed6-6f13308a1d24"
URL = f"https://api.data.gov.in/resource/{RESOURCE}"
FIELDS = ["state", "district", "market", "commodity", "variety", "grade", "arrival_date", "min_price", "max_price", "modal_price"]
SRC = {"state": "State", "district": "District", "market": "Market", "commodity": "Commodity", "variety": "Variety",
       "grade": "Grade", "arrival_date": "Arrival_Date", "min_price": "Min_Price", "max_price": "Max_Price", "modal_price": "Modal_Price"}

def get(params, key, tries=6):
    q = urllib.parse.urlencode({"api-key": key, "format": "json", **params})
    req = urllib.request.Request(f"{URL}?{q}", headers={"User-Agent": "mandi-desk-data-fetch/1.0"})
    for i in range(tries):
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            if e.code in (429, 500, 502, 503, 504) and i < tries - 1:
                time.sleep(min(60, 2 ** i * 3)); continue
            raise SystemExit(f"HTTP {e.code} for {params}")  # key never printed
        except (urllib.error.URLError, TimeoutError):
            if i < tries - 1: time.sleep(2 ** i * 3); continue
            raise

def fetch_day(day, commodity, state, key, limit, raw_dir):
    out = raw_dir / f"{day.isoformat()}_{commodity}.json"
    if out.exists():
        return json.loads(out.read_text(encoding="utf-8"))
    flt = {"filters[State]": state, "filters[Commodity]": commodity, "filters[Arrival_Date]": day.strftime("%d/%m/%Y")}
    # One page per (day, commodity). Measured on 13 Dec 2026: offset paging on this API is not
    # stable (the page at offset 40 repeated rows 30-34 of the page at offset 30 and others were
    # never returned), so a day that needs two pages cannot be trusted. Ask for more than a day holds.
    d = get({**flt, "limit": limit, "offset": 0}, key)
    time.sleep(0.25)  # polite pacing
    rows = d.get("records") or []
    total = int(d.get("total") or 0)
    if total > len(rows):
        raise SystemExit(f"{day} {commodity}: API total {total} > {len(rows)} rows in one page; "
                         f"raise --limit (paging is unstable) or narrow the filters")
    tmp = out.with_suffix(".tmp"); tmp.write_text(json.dumps(rows, ensure_ascii=False), encoding="utf-8"); tmp.replace(out)
    return rows

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--from", dest="start", required=True); ap.add_argument("--to", dest="end", required=True)
    ap.add_argument("--state", default="Maharashtra")
    ap.add_argument("--commodities", default="Onion,Tomato,Potato")
    ap.add_argument("--limit", type=int, default=1000)
    ap.add_argument("--data", default=str(pathlib.Path(__file__).resolve().parent.parent / "data"))
    a = ap.parse_args()
    key = os.environ.get("DATA_GOV_IN_KEY")
    if not key: sys.exit("Set DATA_GOV_IN_KEY (free key from data.gov.in, My Account).")
    data = pathlib.Path(a.data); raw = data / "raw"; raw.mkdir(parents=True, exist_ok=True)
    day, end = dt.date.fromisoformat(a.start), dt.date.fromisoformat(a.end)
    allrows, n_days = [], 0
    while day <= end:
        for c in a.commodities.split(","):
            recs = fetch_day(day, c, a.state, key, a.limit, raw)
            for r in recs:
                row = {f: (str(r.get(SRC[f], "")).strip()) for f in FIELDS}
                row["arrival_date"] = dt.datetime.strptime(row["arrival_date"], "%d/%m/%Y").date().isoformat()
                allrows.append(row)
        n_days += 1
        if n_days % 10 == 0: print(f"{day} done, {len(allrows)} rows so far", flush=True)
        day += dt.timedelta(days=1)
    allrows.sort(key=lambda r: (r["arrival_date"], r["commodity"], r["district"], r["market"], r["variety"], r["grade"]))
    with open(data / "prices.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS, lineterminator="\n"); w.writeheader(); w.writerows(allrows)
    print(f"wrote {len(allrows)} rows to {data / 'prices.csv'}")

if __name__ == "__main__":
    main()
