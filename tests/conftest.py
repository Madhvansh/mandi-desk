import csv, datetime as dt, pathlib
import pytest
from mandi_desk.db import Store

ROOT = pathlib.Path(__file__).resolve().parents[1]

@pytest.fixture(scope="session")
def real(tmp_path_factory):
    return Store(ROOT / "data", tmp_path_factory.mktemp("cache"))

def make_store(tmp, prices, km, extra_markets=()):
    """prices: list of (mandi, date, modal[, grade]); km: {(from, to): km}. Builds the four CSVs and a Store."""
    tmp.mkdir(parents=True, exist_ok=True)
    with open(tmp / "prices.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["state", "district", "market", "commodity", "variety", "grade", "arrival_date", "min_price", "max_price", "modal_price"])
        for row in prices:
            m, d, modal = row[:3]
            grade = row[3] if len(row) > 3 else "FAQ"
            w.writerow(["Maharashtra", "Test", m, "Onion", "Red", grade, d.isoformat(), modal, modal, modal])
    names = sorted({r[0] for r in prices} | {a for a, _ in km} | {b for _, b in km} | set(extra_markets))
    with open(tmp / "markets.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["mandi", "market", "district", "town", "lat", "lon", "coord_source"])
        for i, n in enumerate(names):
            w.writerow([n, n, "Test", n, 20 + i / 10, 74 + i / 10, "fixture"])
    with open(tmp / "distances.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["from_mandi", "to_mandi", "road_km", "source"])
        for a in names:
            for b in names:
                k = 0.0 if a == b else km.get((a, b), km.get((b, a), 999.0))
                w.writerow([a, b, k, "fixture"])
    with open(tmp / "aliases.csv", "w", newline="", encoding="utf-8") as f:
        f.write("alias,canonical,kind\nkanda,Onion,commodity\n")
    (tmp / "README.md").write_text("fixture", encoding="utf-8")
    return Store(tmp, tmp / ".cache")


@pytest.fixture(scope="module")
def monkeypatch_module():
    mp = pytest.MonkeyPatch()
    yield mp
    mp.undo()
