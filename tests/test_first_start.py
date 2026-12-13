"""Brief B10: 'Include the dataset in your repository and load it automatically on first startup.'
The database is built from the CSVs on first start, reused on the next, and rebuilt if a CSV changes."""
import datetime as dt

from conftest import make_store
from mandi_desk.db import Store


def test_first_start_builds_then_reuses_then_rebuilds_on_change(tmp_path):
    day = dt.date(2026, 12, 10)
    s1 = make_store(tmp_path, [("Lasalgaon", day, 2100), ("Nashik", day, 2300)], {("Lasalgaon", "Nashik"): 56.8})
    db = tmp_path / ".cache" / "mandi.duckdb"
    assert db.exists() and s1.q("SELECT count(*) FROM rows")[0][0] == 2
    built = db.stat().st_mtime_ns
    s2 = Store(tmp_path, tmp_path / ".cache")                 # second start, first still open: no rebuild
    assert db.stat().st_mtime_ns == built and s2.q("SELECT count(*) FROM rows")[0][0] == 2
    s1._con.close(); s2._con.close()      # the earlier process has exited (Windows cannot replace an open file)
    with open(tmp_path / "prices.csv", "a", encoding="utf-8", newline="") as f:   # a changed CSV is noticed
        f.write(f"Maharashtra,Test,Nashik,Onion,Red,FAQ,{(day + dt.timedelta(days=1)).isoformat()},2250,2250,2250\n")
    s3 = Store(tmp_path, tmp_path / ".cache")
    assert db.stat().st_mtime_ns != built and s3.q("SELECT count(*) FROM rows")[0][0] == 3
    assert not list((tmp_path / ".cache").glob("*.tmp.duckdb"))   # the build is swapped in whole, no leftovers
