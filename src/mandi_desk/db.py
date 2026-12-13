"""The database: DuckDB built from the four committed CSVs, then reopened read-only.

Row identity is the CSV line number (line 1 is the header). Nothing is deleted:
identical rows collapse to the lowest line (the rest are listed), and suspicious
rows are flagged and excluded from computations with their reason.
"""
from __future__ import annotations

import datetime as dt
import difflib
import hashlib
import os
import threading
import unicodedata
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

import duckdb

ROOT = Path(__file__).resolve().parents[2]
DATA_DIR = Path(os.environ.get("MANDI_DATA", ROOT / "data"))
CACHE_DIR = Path(os.environ.get("MANDI_CACHE", ROOT / ".cache"))
FILES = ("prices.csv", "markets.csv", "distances.csv", "aliases.csv")
READ_CONFIG = {"enable_external_access": "false"}
SCHEMA_VERSION = "4"
VARIETY_GROUPS = [("Red", "Red"), ("Pole", "Red")]   # D1: Pole counts as Red unless strict

BUILD_SQL = """
SET threads = 1;
CREATE TABLE prices AS
SELECT CAST(row_number() OVER () + 1 AS INTEGER) AS line, *
FROM read_csv('{prices}', header = true, auto_detect = false, columns = {{
  'state': 'VARCHAR', 'district': 'VARCHAR', 'market': 'VARCHAR', 'commodity': 'VARCHAR',
  'variety': 'VARCHAR', 'grade': 'VARCHAR', 'arrival_date': 'DATE',
  'min_price': 'DOUBLE', 'max_price': 'DOUBLE', 'modal_price': 'DOUBLE'}});
CREATE TABLE markets AS
SELECT * FROM read_csv('{markets}', header = true, auto_detect = false, columns = {{
  'mandi': 'VARCHAR', 'market': 'VARCHAR', 'district': 'VARCHAR', 'town': 'VARCHAR',
  'lat': 'DOUBLE', 'lon': 'DOUBLE', 'coord_source': 'VARCHAR'}});
CREATE TABLE distances AS
SELECT * FROM read_csv('{distances}', header = true, auto_detect = false, columns = {{
  'from_mandi': 'VARCHAR', 'to_mandi': 'VARCHAR', 'road_km': 'DOUBLE', 'source': 'VARCHAR'}});
CREATE TABLE aliases AS
SELECT * FROM read_csv('{aliases}', header = true, auto_detect = false, columns = {{
  'alias': 'VARCHAR', 'canonical': 'VARCHAR', 'kind': 'VARCHAR'}});
CREATE TABLE variety_groups (variety VARCHAR, grp VARCHAR);
INSERT INTO variety_groups VALUES {groups};

-- identical-row rule: rows equal on every published field count once (lowest line kept)
CREATE TABLE rows AS
SELECT min(p.line) AS line,
       list(p.line ORDER BY p.line)[2:] AS also_published_as,
       m.mandi, p.commodity, p.variety, p.grade, p.arrival_date AS d,
       p.min_price, p.max_price, p.modal_price
FROM prices p JOIN (SELECT DISTINCT mandi, market FROM markets) m USING (market)
GROUP BY m.mandi, p.commodity, p.variety, p.grade, p.arrival_date, p.min_price, p.max_price, p.modal_price;

-- quality flags, trailing only (no flag uses a later date)
CREATE TABLE flagged AS
SELECT r.*,
  CASE WHEN r.modal_price < r.min_price OR r.modal_price > r.max_price THEN 'modal outside min to max'
       WHEN r.modal_price < 100 THEN 'modal under Rs 100'
       WHEN r.n_prior >= 5 AND r.modal_price > 5 * r.med_prior THEN 'more than 5x the trailing 30-day median'
  END AS flag
FROM (SELECT *, median(modal_price) OVER w AS med_prior, count(modal_price) OVER w AS n_prior
      FROM rows
      WINDOW w AS (PARTITION BY mandi, commodity ORDER BY d
                   RANGE BETWEEN INTERVAL 30 DAYS PRECEDING AND INTERVAL 1 DAY PRECEDING)) r;

-- one price per mandi, commodity, variety (grouped or raw) and day: the median of the day's distinct rows
CREATE TABLE daily AS
SELECT 'grp' AS mode, f.mandi, f.commodity, coalesce(g.grp, f.variety) AS variety, f.d,
       CAST(median(f.modal_price) AS DOUBLE) AS price, list(f.line ORDER BY f.line) AS lines,
       count(*) AS n_rows, list(DISTINCT f.variety ORDER BY f.variety) AS labels
FROM flagged f LEFT JOIN variety_groups g USING (variety)
WHERE f.flag IS NULL
GROUP BY f.mandi, f.commodity, coalesce(g.grp, f.variety), f.d
UNION ALL
SELECT 'raw', mandi, commodity, variety, d, CAST(median(modal_price) AS DOUBLE), list(line ORDER BY line),
       count(*), [variety]
FROM flagged WHERE flag IS NULL
GROUP BY mandi, commodity, variety, d;

CREATE TABLE meta (key VARCHAR, value VARCHAR);
"""


def _digest(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def norm(s: str) -> str:
    return unicodedata.normalize("NFC", s or "").strip().casefold()


@dataclass
class Resolved:
    value: Optional[str]
    how: str                       # exact, market, alias, fuzzy, ambiguous, unknown
    options: tuple = ()


class Store:
    """Read-only access to the built database. One instance per process."""

    def __init__(self, data_dir: Path | str | None = None, cache_dir: Path | str | None = None):
        self.data_dir = Path(data_dir or DATA_DIR)
        self.cache_dir = Path(cache_dir or CACHE_DIR)
        self.digests = {f: _digest(self.data_dir / f) for f in FILES}
        self.path = self._build_if_needed()
        self._con = duckdb.connect(str(self.path), read_only=True, config=READ_CONFIG)
        self._lock = threading.Lock()
        self._load_reference()

    # ---------- build ----------
    def _fingerprint(self) -> str:
        return SCHEMA_VERSION + ":" + ",".join(self.digests[f] for f in FILES)

    def _build_if_needed(self) -> Path:
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        path = self.cache_dir / "mandi.duckdb"
        if path.exists():
            try:
                # same settings as the reading connection: DuckDB refuses a second connection to one file with
                # different settings, and that refusal used to be taken as "stale" and trigger a needless rebuild
                with duckdb.connect(str(path), read_only=True, config=READ_CONFIG) as c:
                    fp = c.execute("SELECT value FROM meta WHERE key = 'fingerprint'").fetchone()
                if fp and fp[0] == self._fingerprint():
                    return path
            except duckdb.Error:
                pass
        tmp = self.cache_dir / f"mandi.{os.getpid()}.{threading.get_ident()}.tmp.duckdb"
        if tmp.exists():
            tmp.unlink()
        con = duckdb.connect(str(tmp))
        try:
            p = {k.split(".")[0]: (self.data_dir / k).as_posix().replace("'", "''") for k in FILES}
            groups = ", ".join(f"('{a}', '{b}')" for a, b in VARIETY_GROUPS)
            con.execute(BUILD_SQL.format(groups=groups, **p))
            con.execute("INSERT INTO meta VALUES ('fingerprint', ?)", [self._fingerprint()])
            con.execute("CHECKPOINT")
        finally:
            con.close()
        os.replace(tmp, path)                  # atomic: readers never see a half-built file
        return path

    # ---------- queries ----------
    def q(self, sql: str, params: list | tuple = ()) -> list[tuple]:
        with self._lock:
            cur = self._con.cursor()
            try:
                return cur.execute(sql, list(params)).fetchall()
            finally:
                cur.close()

    def _load_reference(self) -> None:
        r = self.q("SELECT min(d), max(d) FROM rows")[0]
        self.first_date, self.last_date = r
        self.mandis = {}
        for mandi, district, town, lat, lon, src in self.q(
                "SELECT m.mandi, arg_max(m.district, coalesce(p.last_d, DATE '1900-01-01')), any_value(m.town), "
                "any_value(m.lat), any_value(m.lon), any_value(m.coord_source) FROM markets m LEFT JOIN "
                "(SELECT market, max(arrival_date) AS last_d FROM prices GROUP BY market) p USING (market) "
                "GROUP BY m.mandi ORDER BY m.mandi"):  # a mandi listed under two districts takes the one of its latest rows
            # ORDER BY: DuckDB returns groups in a different order from one process to the next, and this order
            # reaches answers (the yards a refusal names, the excluded list the model reads)
            self.mandis[mandi] = {"district": district, "town": town, "lat": lat, "lon": lon, "coord_source": src}
        self.markets = dict(self.q("SELECT market, mandi FROM markets"))
        self.km = {(a, b): k for a, b, k in self.q("SELECT from_mandi, to_mandi, road_km FROM distances")}
        self.commodities = [c for (c,) in self.q("SELECT DISTINCT commodity FROM rows ORDER BY 1")]
        self.varieties = {}
        for c, v in self.q("SELECT DISTINCT commodity, variety FROM rows ORDER BY 1, 2"):
            self.varieties.setdefault(c, []).append(v)
        self.groups = dict(VARIETY_GROUPS)
        self.aliases = {"commodity": {}, "variety": {}, "market": {}}
        for a, c, k in self.q("SELECT alias, canonical, kind FROM aliases"):
            self.aliases.setdefault(k, {})[norm(a)] = c

    # ---------- names ----------
    def resolve_commodity(self, text: str) -> Resolved:
        return self._resolve(text, self.commodities, self.aliases["commodity"])

    def resolve_variety(self, commodity: str, text: str) -> Resolved:
        names = list(self.varieties.get(commodity, []))
        return self._resolve(text, names, self.aliases["variety"])

    def resolve_mandi(self, text: str) -> Resolved:
        t = norm(text)
        exact = [m for m in self.mandis if norm(m) == t]
        if exact:
            return Resolved(exact[0], "exact")
        raw = [mk for mk in self.markets if norm(mk) == t]
        if raw:
            return Resolved(self.markets[raw[0]], "market")
        if t in self.aliases["market"]:
            target = self.aliases["market"][t]
            if target in self.mandis:
                return Resolved(target, "alias")
            if target in self.markets:
                return Resolved(self.markets[target], "alias")
        return self._fuzzy(t, list(self.mandis) + list(self.markets) + list(self.aliases["market"]),
                           lambda s: self.markets.get(s) or self.aliases["market"].get(norm(s)) or s)

    def _resolve(self, text: str, names: list[str], aliases: dict) -> Resolved:
        t = norm(text)
        for n in names:
            if norm(n) == t:
                return Resolved(n, "exact")
        if t in aliases and aliases[t] in names:
            return Resolved(aliases[t], "alias")
        return self._fuzzy(t, names + [a for a, c in aliases.items() if c in names],
                           lambda s: s if s in names else aliases.get(norm(s), s))

    def _fuzzy(self, t: str, pool: list[str], to_canonical) -> Resolved:
        scored = {}
        for s in pool:
            r = difflib.SequenceMatcher(None, t, norm(s)).ratio()
            if r >= 0.85:
                c = to_canonical(s)
                if c in self.markets:
                    c = self.markets[c]
                scored[c] = max(scored.get(c, 0), r)
        if not scored:
            return Resolved(None, "unknown")
        ranked = sorted(scored, key=lambda c: (-scored[c], c))
        if len(ranked) > 1 and scored[ranked[0]] - scored[ranked[1]] < 0.05:
            return Resolved(None, "ambiguous", tuple(ranked[:3]))
        return Resolved(ranked[0], "fuzzy")

    # ---------- series ----------
    def series(self, commodity: str, variety: str, mode: str, mandis: list[str],
               d_from: dt.date, d_to: dt.date) -> dict:
        """{mandi: {date: (price, lines, labels)}} from the daily table."""
        if not mandis:
            return {}
        out: dict = {m: {} for m in mandis}
        for m, d, price, lines, labels in self.q(
                "SELECT mandi, d, price, lines, labels FROM daily WHERE mode = ? AND commodity = ? "
                "AND variety = ? AND d BETWEEN ? AND ? AND list_contains(?, mandi) ORDER BY mandi, d",
                [mode, commodity, variety, d_from, d_to, mandis]):
            out[m][d] = (float(price), list(lines), list(labels))
        return out

    def excluded_rows(self, commodity: str, mandis: list[str], d_from: dt.date, d_to: dt.date) -> list[dict]:
        return [{"line": line, "mandi": m, "date": d.isoformat(), "modal": modal, "reason": flag}
                for line, m, d, modal, flag in self.q(
                    "SELECT line, mandi, d, modal_price, flag FROM flagged WHERE flag IS NOT NULL "
                    "AND commodity = ? AND d BETWEEN ? AND ? AND list_contains(?, mandi) ORDER BY line",
                    [commodity, d_from, d_to, mandis])]


_STORE: Optional[Store] = None
_STORE_LOCK = threading.Lock()


def store() -> Store:
    global _STORE
    with _STORE_LOCK:
        if _STORE is None:
            _STORE = Store()
        return _STORE
