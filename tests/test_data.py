import hashlib
from conftest import ROOT

DIGESTS = {
    "prices.csv": "c336ada8864a08c5ed63a79d944a90453258bf89b98482d9a5722fb369eee7b9",
    "markets.csv": "f72c6f5ec3b9b4689bebad06ff772d28ca6519f3da0041390a3c59eeff8cc1ce",
    "distances.csv": "153c6b1093390de6c63a3e17db1d978b2ef022c76fb949b2412fb3ab7f1b43ec",
    "aliases.csv": "dfefeaf212fcb3f123225dd99bc1bcb21fe4d3fd5614a27eff85c9a6450f31b7",
}

def test_snapshot_digests():
    for name, want in DIGESTS.items():
        assert hashlib.sha256((ROOT / "data" / name).read_bytes()).hexdigest() == want, name

def test_counts(real):
    assert real.q("SELECT count(*) FROM prices")[0][0] == 26354
    assert real.q("SELECT count(*) FROM rows")[0][0] == 22623          # identical-row rule removes 3,731
    assert real.q("SELECT count(*) FROM prices WHERE market NOT IN (SELECT market FROM markets)")[0][0] == 0
    assert real.q("SELECT count(DISTINCT mandi) FROM markets")[0][0] == 114
    assert sum(1 for v in real.mandis.values() if v["lat"] is not None) == 73
    assert len(real.km) == 73 * 73

def test_line_identity(real):
    rows = dict((r[0], r[1:]) for r in real.q("SELECT line, market, variety, arrival_date, modal_price FROM prices WHERE line IN (26148, 22512, 25405, 26274)"))
    assert rows[26148][0] == "APMC Lasalgaon" and rows[26148][3] == 2300
    assert rows[25405][3] == 3251 and rows[26274][3] == 2100
    assert rows[22512][0] == "Lasalgaon(Vinchur)" and str(rows[22512][2]) == "2026-11-10"

def test_aliases_point_at_real_names(real):
    for alias, canon, kind in real.q("SELECT alias, canonical, kind FROM aliases"):
        if kind == "market":
            assert canon in real.mandis or canon in real.markets, alias
        elif kind == "commodity":
            assert canon in real.commodities, alias

def test_dataset_info_lists_arrivals_as_missing(real):
    from mandi_desk.tools import dataset_info
    info = dataset_info(real)["answer"]
    assert any("arrival" in x["field"] for x in info["not_in_data"])
    assert info["today"] == "2026-12-11"
