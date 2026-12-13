"""Independent spec-only reference checker for Mandi Desk (Lane G1).

Standard library + pandas only (no DuckDB, no MCP, no LLM).
Written solely from SPEC_V1_3.md, design-best.md, data/README.md, and data/*.csv.

Usage:
    python -I checker/check_answer.py plan_trucks --json '{"commodity":"Onion","origin":"Lasalgaon","quantity_qtl":160,"max_trucks_per_mandi":1}'
    python -I checker/check_answer.py dataset_info
"""

from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from datetime import date, timedelta
from decimal import Decimal, ROUND_CEILING, ROUND_FLOOR
import difflib
import hashlib
import itertools
import json
import math
from pathlib import Path
import statistics
import sys
from typing import Any, Callable, Optional
import unicodedata

import pandas as pd

DEFAULT_DATA_DIR = Path(__file__).resolve().parent.parent / "data"

DEDUP_COLS = [
    "mandi",
    "commodity",
    "variety",
    "grade",
    "arrival_date",
    "min_price",
    "max_price",
    "modal_price",
]

DEFAULT_COMMISSION_PCT = {
    "Onion": Decimal("4"),
    "Tomato": Decimal("6"),
    "Potato": Decimal("6"),
}

MISSING_DATA_NOTES = [
    {
        "missing": "arrival_quantities",
        "detail": "Agmarknet publishes arrival quantities in a separate report not in this dataset; arrival_date is the report date, not a volume.",
    },
    {"missing": "retail_prices", "detail": "Dataset contains wholesale APMC auction prices only."},
    {"missing": "payment_terms", "detail": "No settlement timing or payment delay records."},
    {"missing": "weather", "detail": "No weather or rainfall data."},
    {"missing": "forecasts", "detail": "Historical prices only; no price forecasts."},
    {
        "missing": "lot_quality_beyond_labels",
        "detail": "Only Agmarknet variety and grade labels are present (almost all rows are Local).",
    },
]


def _dec(val: Any) -> Decimal:
    if isinstance(val, Decimal):
        return val
    if isinstance(val, bool):
        raise ValueError(f"Boolean is not a number: {val}")
    if isinstance(val, int):
        return Decimal(val)
    return Decimal(str(val))


def _num(val: Optional[Decimal]) -> Optional[int | float]:
    """Convert Decimal to clean JSON-friendly int or float."""
    if val is None:
        return None
    if val == val.to_integral_value():
        return int(val)
    return float(val)


def _ceil_dec(val: Decimal) -> int:
    return int(val.to_integral_value(rounding=ROUND_CEILING))


def _floor_dec(val: Decimal) -> int:
    return int(val.to_integral_value(rounding=ROUND_FLOOR))


def _median_dec(values: list[Decimal]) -> Decimal:
    s = sorted(values)
    n = len(s)
    if n == 0:
        raise ValueError("Empty sequence for median")
    mid = n // 2
    if n % 2 == 1:
        return s[mid]
    return (s[mid - 1] + s[mid]) / Decimal(2)


def _quantile_linear(values: list[Decimal], q: float) -> float:
    """Linear-interpolation quantile matching numpy/pandas default."""
    s = sorted(float(v) for v in values)
    n = len(s)
    if n == 0:
        raise ValueError("Empty sequence for quantile")
    if n == 1:
        return s[0]
    pos = q * (n - 1)
    lo = int(math.floor(pos))
    hi = int(math.ceil(pos))
    if lo == hi:
        return s[lo]
    frac = pos - lo
    return s[lo] + frac * (s[hi] - s[lo])


def _norm_text(s: str) -> str:
    return unicodedata.normalize("NFC", str(s)).strip()


def _parse_date(s: str | date) -> date:
    if isinstance(s, date):
        return s
    return date.fromisoformat(str(s).strip())


def _variety_group(commodity: str, variety: str, strict_variety: bool) -> str:
    if not strict_variety and commodity == "Onion" and variety == "Pole":
        return "Red"
    return variety


def _net_per_qtl(
    price: Decimal,
    commission_pct: Decimal,
    commission_paid_by_seller: bool,
    handling_rs_per_qtl: Decimal,
) -> Decimal:
    p = price * (Decimal(1) - commission_pct / Decimal(100)) if commission_paid_by_seller else price
    return p - handling_rs_per_qtl


def _compute_loads(quantity_qtl: Decimal, truck_capacity_qtl: Decimal) -> tuple[int, Optional[Decimal]]:
    """Return (n_full_loads, remainder_qtl_or_None). Full loads first, then at most one remainder."""
    if quantity_qtl <= 0:
        raise ValueError("quantity_qtl must be positive")
    if truck_capacity_qtl <= 0:
        raise ValueError("truck_capacity_qtl must be positive")
    n_full = int(quantity_qtl // truck_capacity_qtl)
    rem = quantity_qtl - Decimal(n_full) * truck_capacity_qtl
    if rem == 0:
        return n_full, None
    return n_full, rem


class MandiDataset:
    """In-memory pandas-loaded representation of the four CSVs (or hand fixtures)."""

    def __init__(
        self,
        prices_df: pd.DataFrame,
        markets_df: pd.DataFrame,
        distances_df: pd.DataFrame,
        aliases_df: pd.DataFrame,
        sha256: Optional[dict[str, str]] = None,
    ) -> None:
        self.sha256 = sha256 or {}
        self.raw_prices = prices_df.copy()
        if "line" not in self.raw_prices.columns:
            self.raw_prices["line"] = range(2, len(self.raw_prices) + 2)
        self.markets = markets_df.copy()
        self.distances = distances_df.copy()
        self.aliases = aliases_df.copy()

        # Trim text fields cleanly
        for col in ["state", "district", "market", "commodity", "variety", "grade", "arrival_date"]:
            if col in self.raw_prices.columns:
                self.raw_prices[col] = self.raw_prices[col].astype(str).map(_norm_text)
        for col in ["mandi", "market", "district"]:
            if col in self.markets.columns:
                self.markets[col] = self.markets[col].astype(str).map(_norm_text)
        if not self.distances.empty:
            self.distances["from_mandi"] = self.distances["from_mandi"].astype(str).map(_norm_text)
            self.distances["to_mandi"] = self.distances["to_mandi"].astype(str).map(_norm_text)
        if not self.aliases.empty:
            for col in ["alias", "canonical", "kind"]:
                self.aliases[col] = self.aliases[col].astype(str).map(_norm_text)

        # Market -> mandi mapping
        self.market_to_mandi: dict[str, str] = dict(
            zip(self.markets["market"], self.markets["mandi"])
        )
        self.raw_prices["mandi"] = self.raw_prices["market"].map(self.market_to_mandi)
        self.unmapped_rows = int(self.raw_prices["mandi"].isna().sum())

        self.all_mandis: list[str] = sorted(self.markets["mandi"].dropna().unique().tolist())
        if "lat" in self.markets.columns:
            geo = self.markets.dropna(subset=["lat"])
            self.geocoded_mandis: set[str] = set(geo["mandi"].unique().tolist())
        else:
            # Hand fixtures without lat column treat all mandis appearing in distances as geocoded.
            self.geocoded_mandis = set(self.distances["from_mandi"].unique().tolist())

        # District per mandi (list of districts observed in markets.csv)
        self.mandi_districts: dict[str, list[str]] = (
            self.markets.groupby("mandi")["district"]
            .apply(lambda s: sorted(set(s.tolist())))
            .to_dict()
        )

        # Distance lookup: dist_map[from_mandi][to_mandi] = Decimal(road_km)
        self.dist_map: dict[str, dict[str, Decimal]] = defaultdict(dict)
        for row in self.distances.itertuples(index=False):
            self.dist_map[row.from_mandi][row.to_mandi] = _dec(row.road_km)

        # Deduplication (SPEC §4): identical on (mandi, commodity, variety, grade, arrival_date, min, max, modal)
        # keeping the lowest line; others stored as also_published_as.
        sorted_raw = self.raw_prices.sort_values("line", kind="mergesort").reset_index(drop=True)
        # Convert numeric price columns to Decimal strings/objects for exact deduplication
        for pcol in ["min_price", "max_price", "modal_price"]:
            sorted_raw[pcol] = sorted_raw[pcol].map(_dec)

        grouped_lines: dict[tuple, list[int]] = defaultdict(list)
        first_indices: list[int] = []
        removed_by_month: Counter[str] = Counter()

        for idx, row in enumerate(sorted_raw.itertuples(index=False)):
            key = (
                row.mandi,
                row.commodity,
                row.variety,
                row.grade,
                row.arrival_date,
                row.min_price,
                row.max_price,
                row.modal_price,
            )
            if key not in grouped_lines:
                first_indices.append(idx)
            else:
                removed_by_month[row.arrival_date[:7]] += 1
            grouped_lines[key].append(int(row.line))

        self.removed_duplicates = len(sorted_raw) - len(first_indices)
        self.removed_by_month = dict(sorted(removed_by_month.items()))

        dedup = sorted_raw.iloc[first_indices].copy().reset_index(drop=True)
        also_pub: list[list[int]] = []
        for row in dedup.itertuples(index=False):
            key = (
                row.mandi,
                row.commodity,
                row.variety,
                row.grade,
                row.arrival_date,
                row.min_price,
                row.max_price,
                row.modal_price,
            )
            lines = grouped_lines[key]
            also_pub.append(lines[1:])
        dedup["also_published_as"] = also_pub
        dedup["date_obj"] = dedup["arrival_date"].map(_parse_date)

        # Compute quality flags (design-best §3, SPEC §4):
        # 1) modal_outside_range: modal < min or modal > max
        # 2) implausible: modal < 100 OR (modal > 5 * trailing 30-day median of (mandi, commodity)
        #    strictly before row's date [d-30d, d-1d], when >= 5 earlier reports exist).
        # Trailing median uses earlier non-outside-range, >=100 rows strictly before d (no future leakage).
        flags: list[Optional[str]] = [None] * len(dedup)
        flag_reasons: list[Optional[str]] = [None] * len(dedup)

        # Pass 1: single-row checks
        for i, row in enumerate(dedup.itertuples(index=False)):
            if row.modal_price < row.min_price or row.modal_price > row.max_price:
                flags[i] = "modal_outside_range"
                flag_reasons[i] = (
                    f"modal ₹{_num(row.modal_price)} outside min–max "
                    f"(₹{_num(row.min_price)}–₹{_num(row.max_price)})"
                )
            elif row.modal_price < Decimal(100):
                flags[i] = "implausible"
                flag_reasons[i] = f"modal ₹{_num(row.modal_price)} under ₹100"

        # Pass 2: trailing 30-day > 5x median check grouped by (mandi, commodity)
        by_mc: dict[tuple[str, str], list[tuple[int, date, Decimal]]] = defaultdict(list)
        for i, row in enumerate(dedup.itertuples(index=False)):
            by_mc[(row.mandi, row.commodity)].append((i, row.date_obj, row.modal_price))

        for _mc, items in by_mc.items():
            # Sort by date, then index (line order)
            items.sort(key=lambda x: (x[1], x[0]))
            # Keep clean historical points (not already flagged) strictly prior to current date
            accepted_history: list[tuple[date, Decimal]] = []
            left = 0
            # Process date-by-date so same-day rows do not contaminate each other
            j = 0
            n_items = len(items)
            while j < n_items:
                cur_d = items[j][1]
                k = j
                while k < n_items and items[k][1] == cur_d:
                    k += 1
                win_start = cur_d - timedelta(days=30)
                while left < len(accepted_history) and accepted_history[left][0] < win_start:
                    left += 1
                # All elements in accepted_history[left:] have win_start <= d < cur_d
                n_earlier = len(accepted_history) - left
                med = (
                    _median_dec([accepted_history[t][1] for t in range(left, len(accepted_history))])
                    if n_earlier >= 5
                    else None
                )
                for idx_row, d_row, modal_row in items[j:k]:
                    if flags[idx_row] is None:
                        if med is not None and modal_row > Decimal(5) * med:
                            flags[idx_row] = "implausible"
                            flag_reasons[idx_row] = (
                                f"modal ₹{_num(modal_row)} more than 5× trailing 30-day median ₹{_num(med)}"
                            )
                        else:
                            accepted_history.append((d_row, modal_row))
                j = k

        dedup["flag"] = flags
        dedup["flag_reason"] = flag_reasons
        self.rows = dedup
        self.clean_rows = dedup[dedup["flag"].isna()].copy().reset_index(drop=True)
        self.flagged_rows = dedup[dedup["flag"].notna()].copy().reset_index(drop=True)

        # Global date bounds (from raw/dedup prices)
        if not self.rows.empty:
            self.date_min: date = self.rows["date_obj"].min()
            self.date_max: date = self.rows["date_obj"].max()
        else:
            self.date_min = date(2026, 6, 1)
            self.date_max = date(2026, 12, 11)

        # Precompute daily tables for both strict_variety=False (Pole->Red) and strict_variety=True
        self.daily_grouped = self._build_daily(strict_variety=False)
        self.daily_strict = self._build_daily(strict_variety=True)

        # Fast indices for daily tables:
        # idx[(strict, commodity, vgrp)][mandi] = sorted list of (date_obj, price_dec, lines_list, varieties_set)
        self._daily_idx: dict[
            tuple[bool, str, str], dict[str, list[tuple[date, Decimal, list[int], set[str]]]]
        ] = {}
        self._daily_by_comm: dict[
            tuple[bool, str], list[tuple[str, str, date, Decimal, list[int], set[str]]]
        ] = {}
        for strict_flag, df_daily in [(False, self.daily_grouped), (True, self.daily_strict)]:
            by_comm: dict[str, list[tuple[str, str, date, Decimal, list[int], set[str]]]] = defaultdict(list)
            for (comm, vgrp), g in df_daily.groupby(["commodity", "vgrp"]):
                m_dict: dict[str, list[tuple[date, Decimal, list[int], set[str]]]] = defaultdict(list)
                for r in g.itertuples(index=False):
                    m_dict[r.mandi].append((r.date_obj, r.price, r.lines, r.raw_varieties))
                    by_comm[comm].append((r.mandi, vgrp, r.date_obj, r.price, r.lines, r.raw_varieties))
                for m in m_dict:
                    m_dict[m].sort(key=lambda x: x[0])
                self._daily_idx[(strict_flag, comm, vgrp)] = dict(m_dict)
            for comm, lst in by_comm.items():
                self._daily_by_comm[(strict_flag, comm)] = lst

        # Vocabulary sets for name resolution
        self.commodities: list[str] = sorted(self.rows["commodity"].unique().tolist())
        self.varieties: list[str] = sorted(self.rows["variety"].unique().tolist())
        self.varieties_by_commodity: dict[str, list[str]] = (
            self.rows.groupby("commodity")["variety"]
            .apply(lambda s: sorted(set(s.tolist())))
            .to_dict()
        )
        self._build_resolvers()

    def _build_daily(self, strict_variety: bool) -> pd.DataFrame:
        if self.clean_rows.empty:
            return pd.DataFrame(
                columns=[
                    "mandi",
                    "commodity",
                    "vgrp",
                    "arrival_date",
                    "date_obj",
                    "district",
                    "price",
                    "n_rows",
                    "lines",
                    "raw_varieties",
                ]
            )
        buckets: dict[tuple[str, str, str, date], dict[str, Any]] = {}
        for r in self.clean_rows.itertuples(index=False):
            vg = _variety_group(r.commodity, r.variety, strict_variety)
            key = (r.mandi, r.commodity, vg, r.date_obj)
            b = buckets.get(key)
            if b is None:
                buckets[key] = {
                    "mandi": r.mandi,
                    "commodity": r.commodity,
                    "vgrp": vg,
                    "arrival_date": r.arrival_date,
                    "date_obj": r.date_obj,
                    "district": r.district,
                    "prices": [r.modal_price],
                    "lines": [int(r.line)],
                    "raw_varieties": {r.variety},
                }
            else:
                b["prices"].append(r.modal_price)
                b["lines"].append(int(r.line))
                b["raw_varieties"].add(r.variety)

        records = []
        for b in buckets.values():
            records.append(
                {
                    "mandi": b["mandi"],
                    "commodity": b["commodity"],
                    "vgrp": b["vgrp"],
                    "arrival_date": b["arrival_date"],
                    "date_obj": b["date_obj"],
                    "district": b["district"],
                    "price": _median_dec(b["prices"]),
                    "n_rows": len(b["lines"]),
                    "lines": sorted(b["lines"]),
                    "raw_varieties": b["raw_varieties"],
                }
            )
        return pd.DataFrame(records)

    def _build_resolvers(self) -> None:
        # Build lookup dicts for commodity, variety, market
        self._alias_by_kind: dict[str, dict[str, set[str]]] = defaultdict(lambda: defaultdict(set))
        if not self.aliases.empty:
            for r in self.aliases.itertuples(index=False):
                self._alias_by_kind[r.kind.lower()][_norm_text(r.alias).lower()].add(r.canonical)

        self._mandi_exact = set(self.all_mandis)
        self._mandi_lower: dict[str, set[str]] = defaultdict(set)
        for m in self.all_mandis:
            self._mandi_lower[m.lower()].add(m)

        self._raw_market_exact: dict[str, set[str]] = defaultdict(set)
        self._raw_market_lower: dict[str, set[str]] = defaultdict(set)
        for r in self.markets.itertuples(index=False):
            self._raw_market_exact[r.market].add(r.mandi)
            self._raw_market_lower[r.market.lower()].add(r.mandi)

        # All searchable strings -> canonical mandi (for fuzzy matching)
        self._market_fuzzy_pool: list[tuple[str, str]] = []
        for m in self.all_mandis:
            self._market_fuzzy_pool.append((m.lower(), m))
        for r in self.markets.itertuples(index=False):
            self._market_fuzzy_pool.append((r.market.lower(), r.mandi))
        for alias_l, cans in self._alias_by_kind["market"].items():
            for c in cans:
                self._market_fuzzy_pool.append((alias_l, c))

    def resolve_market(self, name: str) -> tuple[Optional[str], Optional[str]]:
        """Resolve market/mandi name per SPEC §5:
        exact mandi -> exact raw market -> alias (NFC, CI) -> fuzzy (difflib >= 0.85).
        Returns (canonical_mandi, error_message).
        """
        q = _norm_text(name)
        if not q:
            return None, "empty market name"
        ql = q.lower()

        # 1. Exact mandi (case-sensitive first to distinguish CHANDRAPUR vs Chandrapur)
        if q in self._mandi_exact:
            return q, None
        ci_m = sorted(self._mandi_lower.get(ql, set()))
        if len(ci_m) == 1:
            return ci_m[0], None
        if len(ci_m) > 1:
            return None, f"did you mean {' or '.join(ci_m)}?"

        # 2. Exact raw market name (case-sensitive then case-insensitive)
        cs_r = sorted(self._raw_market_exact.get(q, set()))
        if len(cs_r) == 1:
            return cs_r[0], None
        if len(cs_r) > 1:
            return None, f"did you mean {' or '.join(cs_r)}?"
        ci_r = sorted(self._raw_market_lower.get(ql, set()))
        if len(ci_r) == 1:
            return ci_r[0], None
        if len(ci_r) > 1:
            return None, f"did you mean {' or '.join(ci_r)}?"

        # 3. Alias (case-insensitive, Unicode NFC)
        al = sorted(self._alias_by_kind["market"].get(ql, set()))
        if len(al) == 1:
            return al[0], None
        if len(al) > 1:
            return None, f"did you mean {' or '.join(al)}?"

        # 4. Fuzzy (difflib ratio >= 0.85)
        best_by_mandi: dict[str, float] = {}
        for key_l, mandi in self._market_fuzzy_pool:
            ratio = difflib.SequenceMatcher(None, ql, key_l).ratio()
            if ratio >= 0.85:
                if mandi not in best_by_mandi or ratio > best_by_mandi[mandi]:
                    best_by_mandi[mandi] = ratio
        if len(best_by_mandi) == 1:
            return next(iter(best_by_mandi.keys())), None
        if len(best_by_mandi) > 1:
            ranked = sorted(best_by_mandi.items(), key=lambda kv: (-kv[1], kv[0]))
            names = [m for m, _ in ranked]
            return None, f"did you mean {' or '.join(names[:3])}?"
        return None, f"unknown market: {name}"

    def resolve_commodity(self, name: str) -> tuple[Optional[str], Optional[str]]:
        q = _norm_text(name)
        if not q:
            return None, "empty commodity name"
        ql = q.lower()
        for c in self.commodities:
            if c == q:
                return c, None
        ci = [c for c in self.commodities if c.lower() == ql]
        if len(ci) == 1:
            return ci[0], None
        al = sorted(self._alias_by_kind["commodity"].get(ql, set()))
        if len(al) == 1:
            return al[0], None
        if len(al) > 1:
            return None, f"did you mean {' or '.join(al)}?"
        pool = [(c.lower(), c) for c in self.commodities]
        for alias_l, cans in self._alias_by_kind["commodity"].items():
            for c in cans:
                pool.append((alias_l, c))
        hits: dict[str, float] = {}
        for key_l, can in pool:
            r = difflib.SequenceMatcher(None, ql, key_l).ratio()
            if r >= 0.85 and (can not in hits or r > hits[can]):
                hits[can] = r
        if len(hits) == 1:
            return next(iter(hits.keys())), None
        if len(hits) > 1:
            names = [k for k, _ in sorted(hits.items(), key=lambda kv: (-kv[1], kv[0]))]
            return None, f"did you mean {' or '.join(names)}?"
        return None, f"unknown commodity: {name}"

    def resolve_variety(self, commodity: str, name: str) -> tuple[Optional[str], Optional[str]]:
        q = _norm_text(name)
        if not q:
            return None, "empty variety name"
        ql = q.lower()
        valid = self.varieties_by_commodity.get(commodity, self.varieties)
        for v in valid:
            if v == q:
                return v, None
        ci = [v for v in valid if v.lower() == ql]
        if len(ci) == 1:
            return ci[0], None
        al = sorted(self._alias_by_kind["variety"].get(ql, set()))
        al_valid = [v for v in al if v in valid] or al
        if len(al_valid) == 1:
            return al_valid[0], None
        if len(al_valid) > 1:
            return None, f"did you mean {' or '.join(al_valid)}?"
        pool = [(v.lower(), v) for v in valid]
        for alias_l, cans in self._alias_by_kind["variety"].items():
            for c in cans:
                if c in valid:
                    pool.append((alias_l, c))
        hits: dict[str, float] = {}
        for key_l, can in pool:
            r = difflib.SequenceMatcher(None, ql, key_l).ratio()
            if r >= 0.85 and (can not in hits or r > hits[can]):
                hits[can] = r
        if len(hits) == 1:
            return next(iter(hits.keys())), None
        if len(hits) > 1:
            names = [k for k, _ in sorted(hits.items(), key=lambda kv: (-kv[1], kv[0]))]
            return None, f"did you mean {' or '.join(names)}?"
        return None, f"unknown variety for {commodity}: {name}"

    @classmethod
    def from_csv_dir(cls, data_dir: Path | str = DEFAULT_DATA_DIR) -> "MandiDataset":
        d = Path(data_dir)
        sha256: dict[str, str] = {}
        for fn in ["prices.csv", "markets.csv", "distances.csv", "aliases.csv"]:
            p = d / fn
            sha256[fn] = hashlib.sha256(p.read_bytes()).hexdigest()
        prices_df = pd.read_csv(d / "prices.csv")
        markets_df = pd.read_csv(d / "markets.csv")
        distances_df = pd.read_csv(d / "distances.csv")
        aliases_df = pd.read_csv(d / "aliases.csv")
        return cls(prices_df, markets_df, distances_df, aliases_df, sha256=sha256)

    @classmethod
    def from_frames(
        cls,
        prices_df: pd.DataFrame,
        markets_df: pd.DataFrame,
        distances_df: pd.DataFrame,
        aliases_df: Optional[pd.DataFrame] = None,
    ) -> "MandiDataset":
        if aliases_df is None:
            aliases_df = pd.DataFrame(columns=["alias", "canonical", "kind"])
        return cls(prices_df, markets_df, distances_df, aliases_df)


_DEFAULT_DATASET_CACHE: dict[Path, MandiDataset] = {}


def load_dataset(data_dir: Path | str = DEFAULT_DATA_DIR) -> MandiDataset:
    p = Path(data_dir).resolve()
    ds = _DEFAULT_DATASET_CACHE.get(p)
    if ds is None:
        ds = MandiDataset.from_csv_dir(p)
        _DEFAULT_DATASET_CACHE[p] = ds
    return ds


# =============================================================================
# Exact Brute-Force Assignment Solvers (with Proved Upper-Bound Pruning)
# =============================================================================


def _plan_key(
    total_val: Decimal,
    total_km: Decimal,
    assignment: list[tuple[str, Decimal]],
) -> tuple[Decimal, Decimal, list[tuple[str, Decimal]]]:
    """Comparison key to MINIMIZE (so we negate total_val).
    Tie-breaks per design-best §6 step 6:
      1) higher total value (smaller -total_val)
      2) fewer total km (smaller total_km)
      3) lexicographically smaller sorted list of (mandi, quantity) pairs
    """
    return (-total_val, total_km, sorted(assignment))


def solve_plan_unpruned(
    cand_info: dict[str, dict[str, Any]],
    origin: str,
    n_full: int,
    full_qtl: Decimal,
    rem_qtl: Optional[Decimal],
    max_trucks_per_mandi: Optional[int],
    eligible_full: set[str],
    eligible_rem: set[str],
) -> tuple[Optional[dict[str, Any]], int]:
    """Pure unpruned brute force over EVERY feasible assignment of loads to mandis.

    Enumerates every canonical assignment (combinations with replacement for identical
    full loads x every eligible mandi for the remainder load) with ZERO pruning.
    Used for small-case cross-verification and timing benchmarks.
    """
    full_cands = sorted(eligible_full)
    rem_cands = sorted(eligible_rem) if rem_qtl is not None else [None]

    best_key: Optional[tuple] = None
    best_plan: Optional[dict[str, Any]] = None
    evaluated = 0

    # Enumerate every multiset of size n_full from full_cands (exact symmetry reduction:
    # full loads have identical quantity and value, so permutations have identical value,
    # total km, and sorted (mandi, qtl) list).
    for rem_m in rem_cands:
        for full_combo in itertools.combinations_with_replacement(full_cands, n_full):
            evaluated += 1
            # Check per-mandi cap (origin is never capped)
            if max_trucks_per_mandi is not None:
                counts: Counter[str] = Counter(full_combo)
                if rem_m is not None:
                    counts[rem_m] += 1
                if any(
                    cnt > max_trucks_per_mandi
                    for m, cnt in counts.items()
                    if m != origin
                ):
                    continue
            tot_val = Decimal(0)
            tot_km = Decimal(0)
            assign: list[tuple[str, Decimal]] = []
            for m in full_combo:
                tot_val += cand_info[m]["full_value"]
                tot_km += cand_info[m]["km_eff"]
                assign.append((m, full_qtl))
            if rem_m is not None and rem_qtl is not None:
                tot_val += cand_info[rem_m]["rem_value"]
                tot_km += cand_info[rem_m]["km_eff"]
                assign.append((rem_m, rem_qtl))

            key = _plan_key(tot_val, tot_km, assign)
            if best_key is None or key < best_key:
                best_key = key
                best_plan = {
                    "total_val": tot_val,
                    "total_km": tot_km,
                    "assignment": assign,
                }
    return best_plan, evaluated


def solve_plan_bruteforce(
    cand_info: dict[str, dict[str, Any]],
    origin: str,
    n_full: int,
    full_qtl: Decimal,
    rem_qtl: Optional[Decimal],
    max_trucks_per_mandi: Optional[int],
    eligible_full: set[str],
    eligible_rem: set[str],
    find_runner_up: bool = False,
) -> tuple[Optional[dict[str, Any]], Optional[dict[str, Any]], int]:
    """Exact brute-force branch-and-bound over every assignment of loads to mandis.

    PRUNING BOUND PROOF (provably lossless — never skips an optimum or exact tie):
    1. Symmetry equivalence: All n_full full loads have identical quantity full_qtl,
       identical per-mandi value v_full(m), and identical eligibility set eligible_full.
       Permuting which full load goes to which mandi leaves total_val, total_km, and
       sorted((mandi, qtl)) invariant. Thus enumerating non-decreasing index sequences
       (0 <= i_1 <= i_2 <= ... <= i_{n_full} < M_full) visits every equivalence class
       of full-load assignments exactly once.
    2. Branching order: Order full-load-eligible mandis M_full[0..K-1] in descending
       order of v_full(m) (breaking ties by ascending km_eff, then ascending mandi name).
       Fix the remainder load mandi rem_m (if rem_qtl is not None; otherwise one branch
       with rem_m = None) and set remaining capacity slot[m] = inf if m == origin or
       max_trucks_per_mandi is None, else max_trucks_per_mandi - (1 if m == rem_m else 0).
    3. Upper bound UB(start_idx, r): At recursion state (start_idx, r) with partial
       accumulated value cur_val and r full loads left to assign exclusively among
       mandis j in [start_idx .. K-1] respecting remaining slots rem_slots[j]:
       Let UB(start_idx, r) be the sum of the top r available slot values from j >= start_idx
       (computed greedily since v_full[j] is non-increasing in j).
       Because every feasible completion in this subtree picks exactly r slots from
       {j >= start_idx} without exceeding rem_slots[j], and v_full[start_idx] >= ... >= v_full[K-1],
       for EVERY feasible completion C of this subtree:
           val(C) <= cur_val + UB(start_idx, r).
       Therefore, if we already hold a feasible complete plan with value best_val and
           cur_val + UB(start_idx, r) < best_val    (strictly less, using exact Decimal!),
       NO completion in this subtree can equal or exceed best_val, so pruning this subtree
       is 100% lossless (and strictly preserves all ties where cur_val + UB == best_val,
       so secondary tie-breakers total_km and sorted assignment are always evaluated!).
    4. Runner-up mode (find_runner_up=True): Keep the top 2 distinct canonical plans
       (best1, best2) and prune ONLY when cur_val + UB < best2_val (strictly less than
       the runner-up's value, once 2 distinct feasible plans have been found). By the same
       proof, no plan that could become best1 or best2 is ever pruned.
    """
    full_list = sorted(
        eligible_full,
        key=lambda m: (-cand_info[m]["full_value"], cand_info[m]["km_eff"], m),
    )
    k_full = len(full_list)
    v_full = [cand_info[m]["full_value"] for m in full_list]
    km_full = [cand_info[m]["km_eff"] for m in full_list]
    m_to_idx = {m: i for i, m in enumerate(full_list)}

    if rem_qtl is not None:
        rem_list: list[Optional[str]] = sorted(
            eligible_rem,
            key=lambda m: (-cand_info[m]["rem_value"], cand_info[m]["km_eff"], m),
        )
    else:
        rem_list = [None]

    best1_key: Optional[tuple] = None
    best1_plan: Optional[dict[str, Any]] = None
    best2_key: Optional[tuple] = None
    best2_plan: Optional[dict[str, Any]] = None
    evaluated = 0

    def _record(tot_val: Decimal, tot_km: Decimal, assign: list[tuple[str, Decimal]]) -> None:
        nonlocal best1_key, best1_plan, best2_key, best2_plan, evaluated
        evaluated += 1
        key = _plan_key(tot_val, tot_km, assign)
        plan_obj = {
            "total_val": tot_val,
            "total_km": tot_km,
            "assignment": list(assign),
        }
        if best1_key is None or key < best1_key:
            if find_runner_up and best1_key is not None and key != best1_key:
                best2_key = best1_key
                best2_plan = best1_plan
            best1_key = key
            best1_plan = plan_obj
        elif find_runner_up and key != best1_key:
            if best2_key is None or key < best2_key:
                best2_key = key
                best2_plan = plan_obj

    def _upper_bound(start_idx: int, r: int, slots: list[int]) -> Optional[Decimal]:
        """Exact maximum value achievable from r slots among full_list[start_idx:].
        Returns None if fewer than r total slots remain (infeasible subtree).
        """
        if r == 0:
            return Decimal(0)
        rem_need = r
        ub = Decimal(0)
        for j in range(start_idx, k_full):
            avail = slots[j]
            if avail <= 0:
                continue
            take = avail if avail < rem_need else rem_need
            ub += v_full[j] * Decimal(take)
            rem_need -= take
            if rem_need == 0:
                return ub
        return None  # Not enough remaining slots to place r loads

    def _threshold() -> Optional[Decimal]:
        if find_runner_up:
            return best2_plan["total_val"] if best2_plan is not None else None
        return best1_plan["total_val"] if best1_plan is not None else None

    for rem_m in rem_list:
        if rem_m is not None and rem_qtl is not None:
            base_val = cand_info[rem_m]["rem_value"]
            base_km = cand_info[rem_m]["km_eff"]
            base_assign: list[tuple[str, Decimal]] = [(rem_m, rem_qtl)]
        else:
            base_val = Decimal(0)
            base_km = Decimal(0)
            base_assign = []

        if n_full == 0:
            _record(base_val, base_km, base_assign)
            continue

        slots = [
            n_full
            if (m == origin or max_trucks_per_mandi is None)
            else max(0, max_trucks_per_mandi - (1 if m == rem_m else 0))
            for m in full_list
        ]

        # Check top-level bound before recursing on this rem_m
        ub0 = _upper_bound(0, n_full, slots)
        if ub0 is None:
            continue
        thresh0 = _threshold()
        if thresh0 is not None and base_val + ub0 < thresh0:
            continue

        # Depth-first search over non-decreasing counts c[idx] in [0..min(r, slots[idx])]
        # Iterating c from max down to 0 reaches the greedy optimum FIRST, tightening best_val immediately.
        chosen: list[tuple[str, Decimal]] = list(base_assign)

        def _dfs(idx: int, r: int, cur_val: Decimal, cur_km: Decimal) -> None:
            if r == 0:
                _record(cur_val, cur_km, chosen)
                return
            if idx >= k_full:
                return
            ub = _upper_bound(idx, r, slots)
            if ub is None:
                return
            thresh = _threshold()
            if thresh is not None and cur_val + ub < thresh:
                return

            max_take = min(r, slots[idx])
            m_name = full_list[idx]
            vf = v_full[idx]
            kmf = km_full[idx]
            # Try largest count first so best feasible value is discovered immediately
            for take in range(max_take, -1, -1):
                if take > 0:
                    for _ in range(take):
                        chosen.append((m_name, full_qtl))
                _dfs(
                    idx + 1,
                    r - take,
                    cur_val + vf * Decimal(take),
                    cur_km + kmf * Decimal(take),
                )
                if take > 0:
                    del chosen[-take:]

        _dfs(0, n_full, base_val, base_km)

    return best1_plan, best2_plan, evaluated


# =============================================================================
# Tool 1: dataset_info
# =============================================================================


def run_dataset_info(ds: MandiDataset, args: Optional[dict[str, Any]] = None) -> dict[str, Any]:
    comm_info: dict[str, Any] = {}
    for comm in ds.commodities:
        raw_c = ds.raw_prices[ds.raw_prices["commodity"] == comm]
        ded_c = ds.rows[ds.rows["commodity"] == comm]
        var_info: dict[str, Any] = {}
        for var, g in ded_c.groupby("variety"):
            var_info[str(var)] = {
                "dedup_rows": int(len(g)),
                "first_date": str(g["arrival_date"].min()),
                "last_date": str(g["arrival_date"].max()),
            }
        comm_info[comm] = {
            "raw_rows": int(len(raw_c)),
            "dedup_rows": int(len(ded_c)),
            "varieties": var_info,
        }

    # Lasalgaon open days: Nashik district onion days with >= 5 reporting mandis
    nashik_mandis = set(ds.markets[ds.markets["district"] == "Nashik"]["mandi"].unique())
    onion_nashik = ds.rows[(ds.rows["commodity"] == "Onion") & (ds.rows["mandi"].isin(nashik_mandis))]
    if not onion_nashik.empty:
        per_day = onion_nashik.groupby("arrival_date")["mandi"].nunique()
        open_days = set(per_day[per_day >= 5].index.tolist())
        las_days = set(onion_nashik[onion_nashik["mandi"] == "Lasalgaon"]["arrival_date"].unique().tolist())
        las_open = {"reported": len(open_days & las_days), "nashik_open_days": len(open_days)}
    else:
        las_open = {"reported": 0, "nashik_open_days": 0}

    # Diwali gap: 6 to 12 Nov 2026 Nashik onion mandis per day
    diwali_rows = onion_nashik[
        (onion_nashik["arrival_date"] >= "2026-11-06")
        & (onion_nashik["arrival_date"] <= "2026-11-12")
    ]
    diwali_counts = (
        diwali_rows.groupby("arrival_date")["mandi"].nunique().to_dict()
        if not diwali_rows.empty
        else {}
    )

    return {
        "answer_null": False,
        "raw_rows": int(len(ds.raw_prices)),
        "dedup_rows": int(len(ds.rows)),
        "removed_duplicates": int(ds.removed_duplicates),
        "removed_by_month": ds.removed_by_month,
        "flagged_rows": int(len(ds.flagged_rows)),
        "unmapped_rows": int(ds.unmapped_rows),
        "raw_markets": int(len(ds.markets)),
        "mandis": int(len(ds.all_mandis)),
        "geocoded_mandis": int(len(ds.geocoded_mandis)),
        "distance_pairs": int(len(ds.distances)),
        "aliases": int(len(ds.aliases)),
        "date_min": ds.date_min.isoformat(),
        "date_max": ds.date_max.isoformat(),
        "today": ds.date_max.isoformat(),
        "commodities": comm_info,
        "lasalgaon_open_days": las_open,
        "diwali_gap_nashik_onion_mandis": {str(k): int(v) for k, v in sorted(diwali_counts.items())},
        "notes": {
            "pole_red": "In plan_trucks, compare_prices, and check_trip_quote, Onion variety 'Pole' is grouped with 'Red' unless strict_variety=true. get_prices shows labels as published (falling back to Pole if a mandi has no Red rows).",
            "august_renaming": "Markets were renamed in August 2026 (e.g. 'Lasalgaon APMC' -> 'APMC Lasalgaon') and published under both names from 1 Aug to 2 Sep; markets.csv maps raw names to canonical mandis and identical rows count once.",
            "diwali_gap": "From 6 to 12 Nov 2026, Nashik district dropped from 15–19 onion mandis/day to 0–3; a missing report is a data gap, not proof of closure.",
        },
        "missing_data": MISSING_DATA_NOTES,
        "sha256": ds.sha256,
    }


# =============================================================================
# Tool 2: get_prices
# =============================================================================


def run_get_prices(ds: MandiDataset, args: dict[str, Any]) -> dict[str, Any]:
    commodity_raw = args.get("commodity")
    if not commodity_raw:
        return {"answer_null": True, "reason": "commodity is required", "rows": [], "prices": [], "lines": []}

    commodity, err = ds.resolve_commodity(commodity_raw)
    if err or commodity is None:
        return {"answer_null": True, "reason": err, "rows": [], "prices": [], "lines": []}

    resolved: dict[str, str] = {}
    if commodity != commodity_raw:
        resolved["commodity"] = f"{commodity_raw} -> {commodity}"

    market_raw = args.get("market") if args.get("market") is not None else args.get("mandi")
    mandi: Optional[str] = None
    if market_raw is not None and str(market_raw).strip() != "":
        mandi, merr = ds.resolve_market(str(market_raw))
        if merr or mandi is None:
            return {"answer_null": True, "reason": merr, "rows": [], "prices": [], "lines": []}
        if mandi != market_raw:
            resolved["market"] = f"{market_raw} -> {mandi}"

    variety_raw = args.get("variety")
    variety: Optional[str] = None
    if variety_raw is not None and str(variety_raw).strip() != "":
        variety, verr = ds.resolve_variety(commodity, str(variety_raw))
        if verr or variety is None:
            return {"answer_null": True, "reason": verr, "rows": [], "prices": [], "lines": []}
        if variety != variety_raw:
            resolved["variety"] = f"{variety_raw} -> {variety}"

    strict_variety = bool(args.get("strict_variety", False))
    assumptions: list[dict[str, str]] = []

    # Dates
    date_single = args.get("date")
    date_from_raw = args.get("date_from")
    date_to_raw = args.get("date_to")
    clamped = False

    if date_single is not None:
        d0 = _parse_date(date_single)
        d1 = d0
        if d0 > ds.date_max:
            return {
                "answer_null": True,
                "reason": f"date {d0.isoformat()} is after the last date in the data ({ds.date_max.isoformat()})",
                "rows": [],
                "prices": [],
                "lines": [],
                "resolved": resolved,
            }
    else:
        if date_to_raw is not None:
            d1 = _parse_date(date_to_raw)
            if d1 > ds.date_max:
                d1 = ds.date_max
                clamped = True
                assumptions.append(
                    {
                        "about": "date_to",
                        "chose": f"clamped to {ds.date_max.isoformat()} (last date in data)",
                        "other": "use a date on or before the last date",
                    }
                )
        else:
            d1 = ds.date_max
        if date_from_raw is not None:
            d0 = _parse_date(date_from_raw)
        else:
            d0 = max(ds.date_min, d1 - timedelta(days=6))
            assumptions.append(
                {
                    "about": "date_from",
                    "chose": f"last 7 calendar days ({d0.isoformat()} to {d1.isoformat()})",
                    "other": "pass date or date_from/date_to",
                }
            )
        if d0 > ds.date_max:
            return {
                "answer_null": True,
                "reason": f"date_from {d0.isoformat()} is after the last date in the data ({ds.date_max.isoformat()})",
                "rows": [],
                "prices": [],
                "lines": [],
                "resolved": resolved,
            }
        if d0 > d1:
            return {
                "answer_null": True,
                "reason": f"date_from {d0.isoformat()} is after date_to {d1.isoformat()}",
                "rows": [],
                "prices": [],
                "lines": [],
                "resolved": resolved,
            }

    # Filter deduplicated rows (keep track of flagged rows in the slice for excluded)
    mask = (ds.rows["commodity"] == commodity) & (ds.rows["date_obj"] >= d0) & (ds.rows["date_obj"] <= d1)
    if mandi is not None:
        mask &= ds.rows["mandi"] == mandi

    sub_all = ds.rows[mask]
    pole_fallback_used = False
    if variety is not None:
        sub_var = sub_all[sub_all["variety"] == variety]
        # SPEC §5: get_prices shows labels as published; asked for 'red onion' at a mandi
        # that only has 'Pole', returns the Pole rows and says so in assumptions.
        if (
            sub_var.empty
            and not strict_variety
            and commodity == "Onion"
            and variety == "Red"
        ):
            sub_pole = sub_all[sub_all["variety"] == "Pole"]
            if not sub_pole.empty:
                sub_var = sub_pole
                pole_fallback_used = True
                assumptions.append(
                    {
                        "about": "variety",
                        "chose": "returned 'Pole' rows because this mandi/window has no rows labelled 'Red' (labels shown as published)",
                        "other": "set strict_variety=true to require literal 'Red'",
                    }
                )
        sub_all = sub_var

    flagged = sub_all[sub_all["flag"].notna()]
    clean = sub_all[sub_all["flag"].isna()].sort_values(["arrival_date", "mandi", "line"], kind="mergesort")

    excluded = [
        {"line": int(r.line), "mandi": r.mandi, "date": r.arrival_date, "reason": r.flag_reason}
        for r in flagged.itertuples(index=False)
    ]

    if clean.empty:
        return {
            "answer_null": True,
            "reason": "no matching price rows found",
            "rows": [],
            "prices": [],
            "lines": [],
            "excluded": excluded,
            "assumptions": assumptions,
            "resolved": resolved,
            "coverage": f"data runs {ds.date_min.isoformat()} to {ds.date_max.isoformat()}; queried {d0.isoformat()} to {d1.isoformat()}"
            + (" (date_to clamped)" if clamped else ""),
        }

    limit = args.get("limit")
    if limit is not None:
        clean = clean.head(int(limit))

    out_rows = []
    for r in clean.itertuples(index=False):
        out_rows.append(
            {
                "line": int(r.line),
                "arrival_date": r.arrival_date,
                "mandi": r.mandi,
                "market": r.market,
                "district": r.district,
                "commodity": r.commodity,
                "variety": r.variety,
                "grade": r.grade,
                "min_price": _num(r.min_price),
                "max_price": _num(r.max_price),
                "modal_price": _num(r.modal_price),
                "also_published_as": list(r.also_published_as),
            }
        )

    # Daily medians per (mandi, arrival_date, variety)
    daily_buckets: dict[tuple[str, str, str], list[tuple[Decimal, int]]] = defaultdict(list)
    for r in clean.itertuples(index=False):
        daily_buckets[(r.mandi, r.arrival_date, r.variety)].append((r.modal_price, int(r.line)))
    daily_medians = [
        {
            "mandi": m,
            "date": dt_s,
            "variety": v,
            "median_modal_price": _num(_median_dec([p for p, _ in pts])),
            "lines": sorted(ln for _, ln in pts),
        }
        for (m, dt_s, v), pts in sorted(daily_buckets.items())
    ]

    return {
        "answer_null": False,
        "rows": out_rows,
        "prices": [row["modal_price"] for row in out_rows],
        "lines": sorted(row["line"] for row in out_rows),
        "daily_medians": daily_medians,
        "pole_fallback_used": pole_fallback_used,
        "excluded": excluded,
        "assumptions": assumptions,
        "resolved": resolved,
        "coverage": f"data runs {ds.date_min.isoformat()} to {ds.date_max.isoformat()}; queried {d0.isoformat()} to {d1.isoformat()}"
        + (" (date_to clamped)" if clamped else ""),
    }


# =============================================================================
# Tool 3: compare_prices
# =============================================================================


def run_compare_prices(ds: MandiDataset, args: dict[str, Any]) -> dict[str, Any]:
    commodity_raw = args.get("commodity")
    if not commodity_raw:
        return {"answer_null": True, "reason": "commodity is required", "rows": [], "prices": [], "lines": []}

    commodity, err = ds.resolve_commodity(commodity_raw)
    if err or commodity is None:
        return {"answer_null": True, "reason": err, "rows": [], "prices": [], "lines": []}

    resolved: dict[str, str] = {}
    if commodity != commodity_raw:
        resolved["commodity"] = f"{commodity_raw} -> {commodity}"

    group_by = str(args.get("group_by", "market")).strip().lower()
    if group_by == "mandi":
        group_by = "market"
    if group_by not in ("market", "district", "week"):
        return {
            "answer_null": True,
            "reason": f"invalid group_by '{group_by}' (must be market, district, or week)",
            "rows": [],
            "prices": [],
            "lines": [],
        }

    stat = str(args.get("stat", "median")).strip().lower()
    if stat not in ("median", "mean", "max", "min"):
        return {
            "answer_null": True,
            "reason": f"invalid stat '{stat}' (must be median, mean, max, or min)",
            "rows": [],
            "prices": [],
            "lines": [],
        }

    strict_variety = bool(args.get("strict_variety", False))
    variety_raw = args.get("variety")
    vgrp_filter: Optional[str] = None
    assumptions: list[dict[str, str]] = []
    if variety_raw is not None and str(variety_raw).strip() != "":
        v_res, verr = ds.resolve_variety(commodity, str(variety_raw))
        if verr or v_res is None:
            return {"answer_null": True, "reason": verr, "rows": [], "prices": [], "lines": []}
        if v_res != variety_raw:
            resolved["variety"] = f"{variety_raw} -> {v_res}"
        vgrp_filter = _variety_group(commodity, v_res, strict_variety)
        if not strict_variety and commodity == "Onion" and vgrp_filter == "Red":
            assumptions.append(
                {
                    "about": "variety_grouping",
                    "chose": "counted Onion labelled 'Pole' as 'Red'",
                    "other": "set strict_variety=true to exclude Pole",
                }
            )

    date_from_raw = args.get("date_from")
    date_to_raw = args.get("date_to")
    clamped = False
    if date_to_raw is not None:
        d1 = _parse_date(date_to_raw)
        if d1 > ds.date_max:
            d1 = ds.date_max
            clamped = True
            assumptions.append(
                {
                    "about": "date_to",
                    "chose": f"clamped to {ds.date_max.isoformat()}",
                    "other": "use a date within the dataset",
                }
            )
    else:
        d1 = ds.date_max
    if date_from_raw is not None:
        d0 = _parse_date(date_from_raw)
    else:
        d0 = ds.date_min
        assumptions.append(
            {
                "about": "date_from",
                "chose": f"full dataset start {ds.date_min.isoformat()}",
                "other": "pass date_from and date_to",
            }
        )
    if d0 > ds.date_max or d0 > d1:
        return {
            "answer_null": True,
            "reason": f"no data in range {d0.isoformat()} to {d1.isoformat()}",
            "rows": [],
            "prices": [],
            "lines": [],
            "resolved": resolved,
        }

    daily_df = ds.daily_strict if strict_variety else ds.daily_grouped
    mask = (daily_df["commodity"] == commodity) & (daily_df["date_obj"] >= d0) & (daily_df["date_obj"] <= d1)
    if vgrp_filter is not None:
        mask &= daily_df["vgrp"] == vgrp_filter
    sub = daily_df[mask]

    if sub.empty:
        return {
            "answer_null": True,
            "reason": "no matching daily prices in the requested window",
            "rows": [],
            "prices": [],
            "lines": [],
            "assumptions": assumptions,
            "resolved": resolved,
        }

    min_rep = int(args.get("min_reporting_days", 1))
    limit = args.get("limit", 10)

    # Group daily prices
    groups: dict[str, dict[str, Any]] = {}
    for r in sub.itertuples(index=False):
        if group_by == "market":
            gkey = r.mandi
        elif group_by == "district":
            gkey = r.district
        else:
            # ISO week Monday start YYYY-MM-DD (matches DuckDB date_trunc('week', arrival_date))
            monday = r.date_obj - timedelta(days=r.date_obj.weekday())
            gkey = monday.isoformat()
        g = groups.get(gkey)
        if g is None:
            groups[gkey] = {
                "prices": [r.price],
                "dates": {r.arrival_date},
                "lines": set(r.lines),
                "n_rows": int(r.n_rows),
                "mandis": {r.mandi},
            }
        else:
            g["prices"].append(r.price)
            g["dates"].add(r.arrival_date)
            g["lines"].update(r.lines)
            g["n_rows"] += int(r.n_rows)
            g["mandis"].add(r.mandi)

    out_rows = []
    for gkey, g in groups.items():
        n_days = len(g["dates"])
        if n_days < min_rep:
            continue
        ps: list[Decimal] = g["prices"]
        if stat == "median":
            val = _median_dec(ps)
        elif stat == "mean":
            val = sum(ps, Decimal(0)) / Decimal(len(ps))
        elif stat == "max":
            val = max(ps)
        else:
            val = min(ps)
        out_rows.append(
            {
                "group": gkey,
                "stat": stat,
                "price": round(float(val), 2) if val != val.to_integral_value() else int(val),
                "price_exact": _num(val),
                "n_days": n_days,
                "n_daily_points": len(ps),
                "n_rows": g["n_rows"],
                "n_mandis": len(g["mandis"]),
                "lines": sorted(g["lines"]),
            }
        )

    if not out_rows:
        return {
            "answer_null": True,
            "reason": f"no groups had at least {min_rep} reporting days",
            "rows": [],
            "prices": [],
            "lines": [],
            "assumptions": assumptions,
            "resolved": resolved,
        }

    # Sort: week chronologically (ascending), market/district by (-price_exact, group)
    if group_by == "week":
        out_rows.sort(key=lambda r: r["group"])
    else:
        out_rows.sort(key=lambda r: (-float(r["price_exact"]), r["group"]))

    if limit is not None:
        out_rows = out_rows[: int(limit)]

    all_lines = sorted({ln for r in out_rows for ln in r["lines"]})
    # Partial month detection
    partial_note = ""
    if d0.day == 1 and d1 == ds.date_max:
        next_day = d1 + timedelta(days=1)
        if next_day.month == d1.month:
            partial_note = f" (note: {d1.strftime('%B %Y')} is partial, ending {d1.isoformat()})"

    return {
        "answer_null": False,
        "group_by": group_by,
        "stat": stat,
        "rows": out_rows,
        "prices": [r["price"] for r in out_rows],
        "lines": all_lines,
        "assumptions": assumptions,
        "resolved": resolved,
        "coverage": f"data runs {ds.date_min.isoformat()} to {ds.date_max.isoformat()}; window {d0.isoformat()} to {d1.isoformat()}"
        + (" (date_to clamped)" if clamped else "")
        + partial_note,
    }


# =============================================================================
# Tool 4: plan_trucks (+ Track Record one-truck & full-plan replay)
# =============================================================================


def _evaluate_window_candidates(
    ds: MandiDataset,
    commodity: str,
    vgrp: str,
    origin: str,
    w_start: date,
    w_end: date,
    max_km: Decimal,
    min_reporting_days: int,
    estimator: str,
    strict_variety: bool,
    commission_pct: Decimal,
    commission_paid_by_seller: bool,
    handling_rs_per_qtl: Decimal,
    home_km: Decimal,
    truck_cost_rs_per_km: Decimal,
    full_qtl: Decimal,
    rem_qtl: Optional[Decimal],
) -> tuple[dict[str, dict[str, Any]], list[dict[str, Any]], list[str]]:
    """Build candidate dictionary and exclusion list for a window [w_start, w_end].

    Important spec nuance (documented in README.md):
    - Away mandis require road_km <= max_km, road_km > 0 (same-town 0 km pairs excluded
      per SPEC §17), and >= min_reporting_days daily prices in [w_start, w_end].
    - The origin mandi requires >= 1 daily price in [w_start, w_end] (matching SPEC §6
      and §18.2: 34 decision days = 2 skipped with 0 earlier home prices + 32 evaluated).
    """
    d_from = ds.dist_map.get(origin, {})
    m_series = ds._daily_idx.get((strict_variety, commodity, vgrp), {})

    candidates: dict[str, dict[str, Any]] = {}
    excluded: list[dict[str, Any]] = []
    pole_mandis: list[str] = []

    for mandi in sorted(ds.geocoded_mandis):
        km = d_from.get(mandi)
        if km is None:
            continue
        series = m_series.get(mandi, [])
        win_pts = [(d, p, lns, rvars) for (d, p, lns, rvars) in series if w_start <= d <= w_end]
        n_days = len(win_pts)

        if mandi != origin and km == 0:
            excluded.append(
                {
                    "mandi": mandi,
                    "road_km": 0,
                    "reporting_days": n_days,
                    "reason": "same town, road distance unknown; give a trip cost to include",
                }
            )
            continue

        if mandi != origin and km > max_km:
            if n_days > 0:
                excluded.append(
                    {
                        "mandi": mandi,
                        "road_km": _num(km),
                        "reporting_days": n_days,
                        "reason": f"{_num(km)} km over { _num(max_km) } km limit",
                    }
                )
            continue

        # Within reach (including origin)
        if mandi == origin:
            if n_days == 0:
                excluded.append(
                    {
                        "mandi": mandi,
                        "road_km": 0,
                        "reporting_days": 0,
                        "reason": f"origin has 0 reports in window ({w_start.isoformat()} to {w_end.isoformat()})",
                    }
                )
                continue
        else:
            if n_days < min_reporting_days:
                if n_days > 0:
                    excluded.append(
                        {
                            "mandi": mandi,
                            "road_km": _num(km),
                            "reporting_days": n_days,
                            "reason": f"reported on {n_days} of {(w_end - w_start).days + 1} days, needs {min_reporting_days}",
                        }
                    )
                continue

        # Qualified candidate
        prices = [p for _, p, _, _ in win_pts]
        expected = prices[-1] if estimator == "latest" else _median_dec(prices)
        latest_date, latest_price, _, _ = win_pts[-1]
        net = _net_per_qtl(expected, commission_pct, commission_paid_by_seller, handling_rs_per_qtl)
        km_eff = home_km if mandi == origin else km
        trip_cost = truck_cost_rs_per_km * km_eff
        full_value = full_qtl * net - trip_cost
        rem_value = (rem_qtl * net - trip_cost) if rem_qtl is not None else None
        all_lines = sorted({ln for _, _, lns, _ in win_pts for ln in lns})
        raw_vars = sorted({rv for _, _, _, rvars in win_pts for rv in rvars})
        if "Pole" in raw_vars and not strict_variety:
            pole_mandis.append(mandi)

        day_map = {d: p for d, p, _, _ in win_pts}
        candidates[mandi] = {
            "mandi": mandi,
            "road_km": km,
            "km_eff": km_eff,
            "trip_cost": trip_cost,
            "reporting_days": n_days,
            "expected_price": expected,
            "latest_price": latest_price,
            "latest_date": latest_date.isoformat(),
            "net": net,
            "full_value": full_value,
            "rem_value": rem_value,
            "lines": all_lines,
            "raw_varieties": raw_vars,
            "day_prices": day_map,
        }

    return candidates, excluded, sorted(pole_mandis)


def _matched_day_stats(
    origin_days: dict[date, Decimal],
    away_days: dict[date, Decimal],
    qtl: Decimal,
    extra_trip_cost: Decimal,
    commission_pct: Decimal,
    commission_paid_by_seller: bool,
    handling_rs_per_qtl: Decimal,
) -> tuple[int, int, list[str]]:
    """Return (matched_wins, matched_days, matched_dates_iso) for an away mandi & load qtl."""
    common = sorted(set(origin_days.keys()) & set(away_days.keys()))
    wins = 0
    for d in common:
        net_h = _net_per_qtl(origin_days[d], commission_pct, commission_paid_by_seller, handling_rs_per_qtl)
        net_a = _net_per_qtl(away_days[d], commission_pct, commission_paid_by_seller, handling_rs_per_qtl)
        room = qtl * (net_a - net_h)
        if room > extra_trip_cost:
            wins += 1
    return wins, len(common), [d.isoformat() for d in common]


def _pick_auto_variety(
    ds: MandiDataset,
    commodity: str,
    origin: str,
    w_start: date,
    w_end: date,
    max_km: Decimal,
    strict_variety: bool,
) -> Optional[str]:
    """Pick most reported variety group among mandis in reach in [w_start, w_end]
    (preferring varieties that the origin itself reported if available, matching SPEC §6).
    """
    d_from = ds.dist_map.get(origin, {})
    in_reach = {m for m, km in d_from.items() if km <= max_km and (m == origin or km > 0)}
    rows = ds._daily_by_comm.get((strict_variety, commodity), [])
    counts_all: Counter[str] = Counter()
    origin_vgrps: set[str] = set()
    for m, vg, d, _p, _lns, _rv in rows:
        if m in in_reach and w_start <= d <= w_end:
            counts_all[vg] += 1
            if m == origin:
                origin_vgrps.add(vg)
    if not counts_all:
        return None
    # Prefer variety groups reported by origin if any exist; else overall most reported
    pool = {vg: cnt for vg, cnt in counts_all.items() if vg in origin_vgrps} if origin_vgrps else dict(counts_all)
    return sorted(pool.items(), key=lambda kv: (-kv[1], kv[0]))[0][0]


def run_track_record(
    ds: MandiDataset,
    commodity: str,
    vgrp: str,
    origin: str,
    as_of: date,
    quantity_qtl: Decimal,
    truck_capacity_qtl: Decimal,
    truck_cost_rs_per_km: Decimal,
    max_km: Decimal,
    max_trucks_per_mandi: Optional[int],
    home_km: Decimal,
    commission_pct: Decimal,
    commission_paid_by_seller: bool,
    handling_rs_per_qtl: Decimal,
    days: int,
    min_reporting_days: int,
    estimator: str,
    close_call_rs_per_qtl: Decimal,
    track_days: Optional[int],
    strict_variety: bool,
    min_winning_days: Optional[int] = None,
    start_date_override: Optional[date] = None,
    include_full_plan: bool = True,
) -> dict[str, Any]:
    """Compute BOTH one-truck track record (design-best §6, SPEC §6) AND full-plan replay (SPEC §18.2)."""
    d_from = ds.dist_map.get(origin, {})
    in_reach = {m: km for m, km in d_from.items() if km <= max_km and (m == origin or km > 0)}
    m_series = ds._daily_idx.get((strict_variety, commodity, vgrp), {})

    origin_series = m_series.get(origin, [])
    if start_date_override is not None:
        t_min = start_date_override
    elif track_days is not None:
        t_min = as_of - timedelta(days=track_days - 1)
    else:
        t_min = ds.date_min + timedelta(days=days)

    decision_days = [(d, p) for (d, p, _lns, _rv) in origin_series if t_min <= d <= as_of]

    # Build fast lookup: (mandi, date) -> price
    price_map: dict[tuple[str, date], Decimal] = {}
    for m in in_reach:
        for d, p, _lns, _rv in m_series.get(m, []):
            price_map[(m, d)] = p

    n_full, rem_qtl = _compute_loads(quantity_qtl, truck_capacity_qtl)

    # One-truck counters
    ot_counts = {"skipped": 0, "stayed_home": 0, "won": 0, "not_ahead": 0, "no_report": 0}
    ot_went_gains: list[Decimal] = []
    ot_all_gains: list[Decimal] = []  # includes stayed_home = 0 (SPEC §6 estimator table)
    ot_all_regrets: list[Decimal] = []
    ot_went_regrets: list[Decimal] = []
    ot_details: list[dict[str, Any]] = []

    # Full-plan counters (§18.2)
    fp_counts = {"skipped": 0, "stayed_home": 0, "won": 0, "not_ahead": 0, "no_report": 0}
    fp_beat_home_strict = 0
    fp_total_gain_rs = Decimal(0)
    fp_evaluable_days = 0

    for t, home_price_t in decision_days:
        w_start = t - timedelta(days=days)
        w_end = t - timedelta(days=1)

        cands, _excl, _pole = _evaluate_window_candidates(
            ds=ds,
            commodity=commodity,
            vgrp=vgrp,
            origin=origin,
            w_start=w_start,
            w_end=w_end,
            max_km=max_km,
            min_reporting_days=min_reporting_days,
            estimator=estimator,
            strict_variety=strict_variety,
            commission_pct=commission_pct,
            commission_paid_by_seller=commission_paid_by_seller,
            handling_rs_per_qtl=handling_rs_per_qtl,
            home_km=home_km,
            truck_cost_rs_per_km=truck_cost_rs_per_km,
            full_qtl=truck_capacity_qtl,
            rem_qtl=rem_qtl,
        )

        if origin not in cands:
            ot_counts["skipped"] += 1
            if include_full_plan:
                fp_counts["skipped"] += 1
            ot_details.append({"date": t.isoformat(), "status": "skipped", "reason": "no earlier home price"})
            continue

        # --- One-truck pick (design-best §6): best net per qtl for one full truck ---
        best_m: Optional[str] = None
        best_key: Optional[tuple[Decimal, Decimal, str]] = None
        for m, info in cands.items():
            # Optional min_winning_days filter on full truck if requested
            if min_winning_days is not None and m != origin:
                extra_cost = info["trip_cost"] - cands[origin]["trip_cost"]
                wins_m, _md, _ = _matched_day_stats(
                    cands[origin]["day_prices"],
                    info["day_prices"],
                    truck_capacity_qtl,
                    extra_cost,
                    commission_pct,
                    commission_paid_by_seller,
                    handling_rs_per_qtl,
                )
                if wins_m < min_winning_days:
                    continue
            val_per_q = info["net"] - info["trip_cost"] / truck_capacity_qtl
            key = (-val_per_q, info["km_eff"], m)
            if best_key is None or key < best_key:
                best_key = key
                best_m = m

        assert best_m is not None
        home_real_net = _net_per_qtl(
            home_price_t, commission_pct, commission_paid_by_seller, handling_rs_per_qtl
        ) - (truck_cost_rs_per_km * home_km / truck_capacity_qtl)

        # Hindsight best among all mandis in reach that reported on t
        hs_best = home_real_net
        for m, km in in_reach.items():
            if (m, t) in price_map:
                km_eff = home_km if m == origin else km
                rn = _net_per_qtl(
                    price_map[(m, t)], commission_pct, commission_paid_by_seller, handling_rs_per_qtl
                ) - (truck_cost_rs_per_km * km_eff / truck_capacity_qtl)
                if rn > hs_best:
                    hs_best = rn

        if best_m == origin:
            ot_counts["stayed_home"] += 1
            ot_all_gains.append(Decimal(0))
            ot_all_regrets.append(hs_best - home_real_net)
            ot_details.append({"date": t.isoformat(), "status": "stayed_home", "pick": origin, "gain_rs_per_qtl": 0})
        elif (best_m, t) not in price_map:
            ot_counts["no_report"] += 1
            ot_details.append({"date": t.isoformat(), "status": "no_report", "pick": best_m})
        else:
            pick_real = _net_per_qtl(
                price_map[(best_m, t)], commission_pct, commission_paid_by_seller, handling_rs_per_qtl
            ) - (truck_cost_rs_per_km * in_reach[best_m] / truck_capacity_qtl)
            gain = pick_real - home_real_net
            regret = hs_best - pick_real
            status = "won" if gain > close_call_rs_per_qtl else "not_ahead"
            ot_counts[status] += 1
            ot_went_gains.append(gain)
            ot_all_gains.append(gain)
            ot_all_regrets.append(regret)
            ot_went_regrets.append(regret)
            ot_details.append(
                {
                    "date": t.isoformat(),
                    "status": status,
                    "pick": best_m,
                    "gain_rs_per_qtl": round(float(gain), 2),
                    "regret_rs_per_qtl": round(float(regret), 2),
                }
            )

        # --- Full-plan replay (§18.2) ---
        if include_full_plan:
            elig_full = set(cands.keys())
            elig_rem = set(cands.keys())
            if min_winning_days is not None:
                elig_full = {origin}
                elig_rem = {origin}
                for m, info in cands.items():
                    if m == origin:
                        continue
                    extra_cost = info["trip_cost"] - cands[origin]["trip_cost"]
                    wf, _, _ = _matched_day_stats(
                        cands[origin]["day_prices"],
                        info["day_prices"],
                        truck_capacity_qtl,
                        extra_cost,
                        commission_pct,
                        commission_paid_by_seller,
                        handling_rs_per_qtl,
                    )
                    if wf >= min_winning_days:
                        elig_full.add(m)
                    if rem_qtl is not None:
                        wr, _, _ = _matched_day_stats(
                            cands[origin]["day_prices"],
                            info["day_prices"],
                            rem_qtl,
                            extra_cost,
                            commission_pct,
                            commission_paid_by_seller,
                            handling_rs_per_qtl,
                        )
                        if wr >= min_winning_days:
                            elig_rem.add(m)

            fp_best, _, _ = solve_plan_bruteforce(
                cand_info=cands,
                origin=origin,
                n_full=n_full,
                full_qtl=truck_capacity_qtl,
                rem_qtl=rem_qtl,
                max_trucks_per_mandi=max_trucks_per_mandi,
                eligible_full=elig_full,
                eligible_rem=elig_rem,
                find_runner_up=False,
            )
            assert fp_best is not None
            assign = fp_best["assignment"]
            if all(m == origin for m, _ in assign):
                fp_counts["stayed_home"] += 1
                fp_evaluable_days += 1
            elif any((m, t) not in price_map for m, _ in assign):
                fp_counts["no_report"] += 1
            else:
                n_trucks = len(assign)
                home_tot_real = (
                    quantity_qtl
                    * _net_per_qtl(home_price_t, commission_pct, commission_paid_by_seller, handling_rs_per_qtl)
                    - Decimal(n_trucks) * truck_cost_rs_per_km * home_km
                )
                plan_tot_real = Decimal(0)
                for m, q in assign:
                    km_eff = home_km if m == origin else in_reach[m]
                    plan_tot_real += (
                        q
                        * _net_per_qtl(
                            price_map[(m, t)], commission_pct, commission_paid_by_seller, handling_rs_per_qtl
                        )
                        - truck_cost_rs_per_km * km_eff
                    )
                g_rs = plan_tot_real - home_tot_real
                fp_total_gain_rs += g_rs
                fp_evaluable_days += 1
                if g_rs > 0:
                    fp_beat_home_strict += 1
                if g_rs / quantity_qtl > close_call_rs_per_qtl:
                    fp_counts["won"] += 1
                else:
                    fp_counts["not_ahead"] += 1

    # Sanity invariant: every decision day accounted for
    assert sum(ot_counts.values()) == len(decision_days)
    if include_full_plan:
        assert sum(fp_counts.values()) == len(decision_days)

    mean_gain_all = (
        round(float(sum(ot_all_gains, Decimal(0)) / Decimal(len(ot_all_gains))), 2)
        if ot_all_gains
        else None
    )
    mean_gain_went = (
        round(float(sum(ot_went_gains, Decimal(0)) / Decimal(len(ot_went_gains))), 2)
        if ot_went_gains
        else None
    )
    median_gain_went = round(float(_median_dec(ot_went_gains)), 2) if ot_went_gains else None
    p25_gain_went = round(_quantile_linear(ot_went_gains, 0.25), 2) if ot_went_gains else None
    p75_gain_went = round(_quantile_linear(ot_went_gains, 0.75), 2) if ot_went_gains else None
    median_regret_all = round(float(_median_dec(ot_all_regrets)), 2) if ot_all_regrets else None
    median_regret_went = round(float(_median_dec(ot_went_regrets)), 2) if ot_went_regrets else None

    result: dict[str, Any] = {
        "decision_days": len(decision_days),
        "skipped": ot_counts["skipped"],
        "stayed_home": ot_counts["stayed_home"],
        "won": ot_counts["won"],
        "not_ahead": ot_counts["not_ahead"],
        "no_report": ot_counts["no_report"],
        "n_scored_all": len(ot_all_gains),
        "n_scored_went": len(ot_went_gains),
        "mean_gain_all_rs_per_qtl": mean_gain_all,
        "mean_gain_went_rs_per_qtl": mean_gain_went,
        "median_gain_went_rs_per_qtl": median_gain_went,
        "iqr_gain_went_rs_per_qtl": [p25_gain_went, p75_gain_went] if ot_went_gains else None,
        "median_regret_all_rs_per_qtl": median_regret_all,
        "median_regret_went_rs_per_qtl": median_regret_went,
        "details": ot_details,
    }
    if include_full_plan:
        result["full_plan"] = {
            "decision_days": len(decision_days),
            "non_skipped_days": len(decision_days) - fp_counts["skipped"],
            "evaluable_days": fp_evaluable_days,
            "skipped": fp_counts["skipped"],
            "stayed_home": fp_counts["stayed_home"],
            "won_by_close_call": fp_counts["won"],
            "beat_home_strict": fp_beat_home_strict,
            "not_ahead": fp_counts["not_ahead"],
            "no_report": fp_counts["no_report"],
            "total_gain_rs": round(float(fp_total_gain_rs), 2),
        }
    return result


def _order_plan_loads(
    assignment: list[tuple[str, Decimal]],
    cand_info: dict[str, dict[str, Any]],
    full_qtl: Decimal,
) -> list[tuple[str, Decimal]]:
    """Deterministic display order: full loads first (descending value, ascending km, ascending mandi),
    followed by remainder load.
    """
    def _sort_key(item: tuple[str, Decimal]) -> tuple:
        m, q = item
        info = cand_info[m]
        val = info["full_value"] if q == full_qtl else info["rem_value"]
        return (-q, -val, info["km_eff"], m)

    return sorted(assignment, key=_sort_key)


def run_plan_trucks(ds: MandiDataset, args: dict[str, Any]) -> dict[str, Any]:
    # Validate required inputs
    commodity_raw = args.get("commodity")
    origin_raw = args.get("origin")
    qty_raw = args.get("quantity_qtl")
    if not commodity_raw or not origin_raw or qty_raw is None:
        return {
            "answer_null": True,
            "reason": "commodity, origin, and quantity_qtl are required",
            "lines": [],
        }

    commodity, err = ds.resolve_commodity(str(commodity_raw))
    if err or commodity is None:
        return {"answer_null": True, "reason": err, "lines": []}

    origin, oerr = ds.resolve_market(str(origin_raw))
    if oerr or origin is None:
        return {"answer_null": True, "reason": oerr, "lines": []}

    resolved: dict[str, str] = {}
    if commodity != commodity_raw:
        resolved["commodity"] = f"{commodity_raw} -> {commodity}"
    if origin != origin_raw:
        resolved["origin"] = f"{origin_raw} -> {origin}"

    if origin not in ds.geocoded_mandis:
        # Name same-district geocoded mandis if any, else top geocoded mandis
        orig_dists = set(ds.mandi_districts.get(origin, []))
        same_dist = sorted(
            m for m in ds.geocoded_mandis if set(ds.mandi_districts.get(m, [])) & orig_dists
        )
        suggestions = same_dist[:5] if same_dist else sorted(ds.geocoded_mandis)[:5]
        return {
            "answer_null": True,
            "reason": f"origin '{origin}' has no coordinates (outside the 73-mandi planner reach); valid mandis include: {', '.join(suggestions)}",
            "suggested_origins": suggestions,
            "resolved": resolved,
            "lines": [],
        }

    quantity_qtl = _dec(qty_raw)
    truck_capacity_qtl = _dec(args.get("truck_capacity_qtl", 70))
    if quantity_qtl <= 0 or truck_capacity_qtl <= 0:
        return {
            "answer_null": True,
            "reason": "quantity_qtl and truck_capacity_qtl must be positive",
            "resolved": resolved,
            "lines": [],
        }

    truck_cost_rs_per_km = _dec(args.get("truck_cost_rs_per_km", 80))
    max_km = _dec(args.get("max_km", 150))
    cap_raw = args.get("max_trucks_per_mandi", None)
    max_trucks_per_mandi = int(cap_raw) if cap_raw is not None else None
    if max_trucks_per_mandi is not None and max_trucks_per_mandi < 1:
        return {"answer_null": True, "reason": "max_trucks_per_mandi must be >= 1 or null", "lines": []}

    home_km = _dec(args.get("home_km", 0))
    comm_raw = args.get("commission_pct", None)
    commission_pct = _dec(comm_raw) if comm_raw is not None else DEFAULT_COMMISSION_PCT.get(commodity, Decimal("4"))
    commission_paid_by_seller = bool(args.get("commission_paid_by_seller", False))
    handling_rs_per_qtl = _dec(args.get("handling_rs_per_qtl", 7))
    days = int(args.get("days", 7))
    min_reporting_days = int(args.get("min_reporting_days", 4))
    estimator = str(args.get("estimator", "latest")).strip().lower()
    if estimator not in ("latest", "median"):
        return {"answer_null": True, "reason": f"invalid estimator '{estimator}'", "lines": []}
    close_call_rs_per_qtl = _dec(args.get("close_call_rs_per_qtl", 10))
    track_days = int(args.get("track_days", 60))
    strict_variety = bool(args.get("strict_variety", False))
    min_winning_days_raw = args.get("min_winning_days", None)
    min_winning_days = int(min_winning_days_raw) if min_winning_days_raw is not None else None
    include_track_record = bool(args.get("include_track_record", True))

    assumptions: list[dict[str, str]] = []
    as_of_raw = args.get("as_of")
    clamped = False
    if as_of_raw is not None:
        as_of = _parse_date(as_of_raw)
        if as_of > ds.date_max:
            as_of = ds.date_max
            clamped = True
            assumptions.append(
                {
                    "about": "as_of",
                    "chose": f"clamped to {ds.date_max.isoformat()} (last date in data)",
                    "other": "set as_of on or before the last date",
                }
            )
    else:
        as_of = ds.date_max
        assumptions.append(
            {
                "about": "tomorrow",
                "chose": f"next trading day after {ds.date_max.isoformat()}",
                "other": "set as_of",
            }
        )

    w_start = as_of - timedelta(days=days - 1)
    w_end = as_of

    # Resolve or auto-pick variety
    variety_raw = args.get("variety")
    if variety_raw is not None and str(variety_raw).strip() != "":
        v_res, verr = ds.resolve_variety(commodity, str(variety_raw))
        if verr or v_res is None:
            return {"answer_null": True, "reason": verr, "resolved": resolved, "lines": []}
        if v_res != variety_raw:
            resolved["variety"] = f"{variety_raw} -> {v_res}"
        vgrp = _variety_group(commodity, v_res, strict_variety)
    else:
        auto_v = _pick_auto_variety(ds, commodity, origin, w_start, w_end, max_km, strict_variety)
        if auto_v is None:
            return {
                "answer_null": True,
                "reason": f"no {commodity} prices found within {_num(max_km)} km of {origin} in {w_start.isoformat()} to {w_end.isoformat()}",
                "resolved": resolved,
                "lines": [],
            }
        vgrp = auto_v
        assumptions.append(
            {
                "about": "variety",
                "chose": f"{vgrp} (most reported {commodity} variety group in reach)",
                "other": "specify variety to change it",
            }
        )

    n_full, rem_qtl = _compute_loads(quantity_qtl, truck_capacity_qtl)
    n_trucks = n_full + (1 if rem_qtl is not None else 0)

    candidates, excluded, pole_mandis = _evaluate_window_candidates(
        ds=ds,
        commodity=commodity,
        vgrp=vgrp,
        origin=origin,
        w_start=w_start,
        w_end=w_end,
        max_km=max_km,
        min_reporting_days=min_reporting_days,
        estimator=estimator,
        strict_variety=strict_variety,
        commission_pct=commission_pct,
        commission_paid_by_seller=commission_paid_by_seller,
        handling_rs_per_qtl=handling_rs_per_qtl,
        home_km=home_km,
        truck_cost_rs_per_km=truck_cost_rs_per_km,
        full_qtl=truck_capacity_qtl,
        rem_qtl=rem_qtl,
    )

    if pole_mandis and not strict_variety and commodity == "Onion" and vgrp == "Red":
        assumptions.append(
            {
                "about": "variety_grouping",
                "chose": f"counted 'Pole' as 'Red' (mandis with Pole rows: {', '.join(pole_mandis)})",
                "other": "set strict_variety=true to exclude Pole",
            }
        )

    # Check if origin has price in the window (SPEC §17: never silently change home)
    # Decision D8 (13 Dec): with no home price in the window, plan over the away mandis only. Home is never
    # replaced; selling at home is simply not an option, so there is no home total, gain or track record.
    no_home = origin not in candidates and min_winning_days is None and len(candidates) > 0
    solve_origin = "__NO_ORIGIN__" if no_home else origin
    if origin not in candidates and not no_home:
        nearby = sorted(
            [(m, _num(info["road_km"])) for m, info in candidates.items()],
            key=lambda x: (x[1], x[0]),
        )[:5]
        return {
            "answer_null": True,
            "reason": f"origin '{origin}' has no {commodity} ({vgrp}) prices in {w_start.isoformat()} to {w_end.isoformat()}",
            "nearby_with_prices": [{"mandi": m, "road_km": km} for m, km in nearby],
            "n_candidates": len(candidates),
            "n_excluded": len(excluded),
            "excluded": excluded,
            "assumptions": assumptions,
            "resolved": resolved,
            "lines": [],
        }

    if not no_home and candidates[origin]["reporting_days"] < min_reporting_days:
        assumptions.append(
            {
                "about": "origin_reporting_days",
                "chose": f"included origin '{origin}' with {candidates[origin]['reporting_days']} of {days} days (< {min_reporting_days}) so home baseline exists",
                "other": "away mandis still require min_reporting_days",
            }
        )

    # Compute matched-day stats for every away candidate for full and remainder loads
    origin_days = candidates[origin]["day_prices"] if not no_home else {}
    origin_trip_cost = candidates[origin]["trip_cost"] if not no_home else Decimal(0)
    matched_full: dict[str, tuple[int, int, list[str]]] = {}
    matched_rem: dict[str, tuple[int, int, list[str]]] = {}
    for m, info in candidates.items():
        if m == origin or no_home:
            continue
        extra_cost = info["trip_cost"] - origin_trip_cost
        matched_full[m] = _matched_day_stats(
            origin_days,
            info["day_prices"],
            truck_capacity_qtl,
            extra_cost,
            commission_pct,
            commission_paid_by_seller,
            handling_rs_per_qtl,
        )
        if rem_qtl is not None:
            matched_rem[m] = _matched_day_stats(
                origin_days,
                info["day_prices"],
                rem_qtl,
                extra_cost,
                commission_pct,
                commission_paid_by_seller,
                handling_rs_per_qtl,
            )

    # Eligibility under optional min_winning_days (§18.2)
    all_cand_set = set(candidates.keys())
    if min_winning_days is not None:
        elig_full = {origin} | {
            m for m in candidates if m != origin and matched_full[m][0] >= min_winning_days
        }
        elig_rem = (
            {origin}
            | {m for m in candidates if m != origin and matched_rem[m][0] >= min_winning_days}
            if rem_qtl is not None
            else set()
        )
    else:
        elig_full = set(all_cand_set)
        elig_rem = set(all_cand_set) if rem_qtl is not None else set()

    # Solve exact plan (plus runner-up certificate)
    best_plan, runner_up, plans_evaluated = solve_plan_bruteforce(
        cand_info=candidates,
        origin=solve_origin,
        n_full=n_full,
        full_qtl=truck_capacity_qtl,
        rem_qtl=rem_qtl,
        max_trucks_per_mandi=max_trucks_per_mandi,
        eligible_full=elig_full,
        eligible_rem=elig_rem,
        find_runner_up=True,
    )
    if best_plan is None and no_home:
        return {"answer_null": True, "reason": f"origin '{origin}' has no price and the away mandis cannot take "
                "every load under max_trucks_per_mandi", "resolved": resolved, "lines": []}
    assert best_plan is not None

    # Unconstrained solve (same min_winning_days, no per-mandi cap) -> cap_cost_rs
    unconstrained_plan, _, _ = solve_plan_bruteforce(
        cand_info=candidates,
        origin=solve_origin,
        n_full=n_full,
        full_qtl=truck_capacity_qtl,
        rem_qtl=rem_qtl,
        max_trucks_per_mandi=None,
        eligible_full=elig_full,
        eligible_rem=elig_rem,
        find_runner_up=False,
    )
    assert unconstrained_plan is not None

    # No-rule solve (same cap, min_winning_days=None) -> rule_cost_rs (§18.2)
    if min_winning_days is not None:
        no_rule_plan, _, _ = solve_plan_bruteforce(
            cand_info=candidates,
            origin=origin,
            n_full=n_full,
            full_qtl=truck_capacity_qtl,
            rem_qtl=rem_qtl,
            max_trucks_per_mandi=max_trucks_per_mandi,
            eligible_full=all_cand_set,
            eligible_rem=all_cand_set if rem_qtl is not None else set(),
            find_runner_up=False,
        )
        assert no_rule_plan is not None
        rule_cost_dec = no_rule_plan["total_val"] - best_plan["total_val"]
    else:
        rule_cost_dec = Decimal(0)

    ordered_assign = _order_plan_loads(best_plan["assignment"], candidates, truck_capacity_qtl)
    plan_total_dec = best_plan["total_val"]
    home_total_dec = (
        quantity_qtl * candidates[origin]["net"] - Decimal(n_trucks) * origin_trip_cost
    ) if not no_home else None
    gain_dec = (plan_total_dec - home_total_dec) if home_total_dec is not None else None
    cap_cost_dec = unconstrained_plan["total_val"] - plan_total_dec

    # SPEC §17 Result Invariants — checked before returning!
    sum_q = sum((q for _, q in ordered_assign), Decimal(0))
    sum_load_vals = sum(
        (
            candidates[m]["full_value"] if q == truck_capacity_qtl else candidates[m]["rem_value"]
            for m, q in ordered_assign
        ),
        Decimal(0),
    )
    assert sum_q == quantity_qtl, f"Invariant failed: sum_q {sum_q} != {quantity_qtl}"
    assert sum_load_vals == plan_total_dec, f"Invariant failed: sum_load_vals {sum_load_vals} != {plan_total_dec}"
    assert gain_dec is None or gain_dec >= 0, f"Invariant failed: gain_rs {gain_dec} < 0"
    assert cap_cost_dec >= 0, f"Invariant failed: cap_cost_rs {cap_cost_dec} < 0"
    assert rule_cost_dec >= 0, f"Invariant failed: rule_cost_rs {rule_cost_dec} < 0"

    # Build loads detail & per_truck (away trucks, R1)
    plan_list = [{"mandi": m, "qtl": _num(q)} for m, q in ordered_assign]
    loads_detail = []
    per_truck_away = []
    for m, q in ordered_assign:
        info = candidates[m]
        is_home = m == origin
        load_val = info["full_value"] if q == truck_capacity_qtl else info["rem_value"]
        load_entry = {
            "mandi": m,
            "qtl": _num(q),
            "is_home": is_home,
            "road_km": _num(info["km_eff"]),
            "expected_price_rs_per_qtl": _num(info["expected_price"]),
            "latest_price_rs_per_qtl": _num(info["latest_price"]),
            "latest_date": info["latest_date"],
            "net_rs_per_qtl": _num(info["net"]),
            "trip_cost_rs": _num(info["trip_cost"]),
            "load_value_rs": _num(load_val),
            "lines": info["lines"],
        }
        loads_detail.append(load_entry)
        if not is_home and not no_home:
            extra_cost = info["trip_cost"] - origin_trip_cost
            be_rs_per_qtl = _ceil_dec(extra_cost / q)
            mw, md, md_dates = matched_full[m] if q == truck_capacity_qtl else matched_rem[m]
            per_truck_away.append(
                {
                    "mandi": m,
                    "qtl": _num(q),
                    "road_km": _num(info["road_km"]),
                    "trip_cost_rs": _num(info["trip_cost"]),
                    "extra_trip_cost_rs": _num(extra_cost),
                    "break_even_rs_per_qtl": be_rs_per_qtl,
                    "matched_wins": mw,
                    "matched_days": md,
                    "matched_dates": md_dates,
                }
            )

    # Distance to next best & close calls (design-best §6 step 7, SPEC §6, R5)
    qtl_by_mandi: dict[str, Decimal] = defaultdict(Decimal)
    for m, q in ordered_assign:
        qtl_by_mandi[m] += q

    distance_to_next_best = []
    for m in sorted(qtl_by_mandi.keys(), key=lambda x: (-qtl_by_mandi[x], x)):
        sub_cands = {k: v for k, v in candidates.items() if k != m}
        sub_ef = elig_full - {m}
        sub_er = elig_rem - {m}
        # Note: if removing origin, no mandi is uncapped (every remaining away mandi still obeys max_trucks_per_mandi)
        alt_origin = solve_origin if m != origin else "__NO_ORIGIN__"
        alt_plan, _, _ = solve_plan_bruteforce(
            cand_info=sub_cands,
            origin=alt_origin,
            n_full=n_full,
            full_qtl=truck_capacity_qtl,
            rem_qtl=rem_qtl,
            max_trucks_per_mandi=max_trucks_per_mandi,
            eligible_full=sub_ef,
            eligible_rem=sub_er,
            find_runner_up=False,
        )
        if alt_plan is None:
            distance_to_next_best.append(
                {
                    "mandi": m,
                    "qtl": _num(qtl_by_mandi[m]),
                    "alt_total_rs": None,
                    "gap_rs_per_qtl": None,
                    "close_call": False,
                    "note": "no feasible alternative without this mandi",
                }
            )
        else:
            gap_per_q = (plan_total_dec - alt_plan["total_val"]) / qtl_by_mandi[m]
            comm_factor = (
                Decimal(1) - commission_pct / Decimal(100)
                if commission_paid_by_seller
                else Decimal(1)
            )
            price_drop_margin = gap_per_q / comm_factor if comm_factor > 0 else gap_per_q
            distance_to_next_best.append(
                {
                    "mandi": m,
                    "qtl": _num(qtl_by_mandi[m]),
                    "alt_total_rs": _num(alt_plan["total_val"]),
                    "gap_rs_per_qtl": _num(gap_per_q),
                    "price_drop_margin_rs_per_qtl": _num(price_drop_margin),
                    "close_call": bool(gap_per_q < close_call_rs_per_qtl),
                }
            )

    # Runner-up certificate (SPEC §19)
    certificate: dict[str, Any] = {
        "plans_evaluated": plans_evaluated,
        "runner_up": None,
    }
    if runner_up is not None:
        ru_ordered = _order_plan_loads(runner_up["assignment"], candidates, truck_capacity_qtl)
        certificate["runner_up"] = {
            "plan": [{"mandi": m, "qtl": _num(q)} for m, q in ru_ordered],
            "total_rs": _num(runner_up["total_val"]),
            "gap_rs": _num(plan_total_dec - runner_up["total_val"]),
        }

    # Lines across all candidate mandis in the window, plus plan-only lines
    cand_lines = sorted({ln for info in candidates.values() for ln in info["lines"]})
    plan_mandis = {m for m, _ in ordered_assign} | ({origin} if not no_home else set())
    plan_lines = sorted({ln for m in plan_mandis for ln in candidates[m]["lines"]})

    # Track record (optional flag so fuzzing can still run quickly or full)
    tr = (
        run_track_record(
            ds=ds,
            commodity=commodity,
            vgrp=vgrp,
            origin=origin,
            as_of=as_of,
            quantity_qtl=quantity_qtl,
            truck_capacity_qtl=truck_capacity_qtl,
            truck_cost_rs_per_km=truck_cost_rs_per_km,
            max_km=max_km,
            max_trucks_per_mandi=max_trucks_per_mandi,
            home_km=home_km,
            commission_pct=commission_pct,
            commission_paid_by_seller=commission_paid_by_seller,
            handling_rs_per_qtl=handling_rs_per_qtl,
            days=days,
            min_reporting_days=min_reporting_days,
            estimator=estimator,
            close_call_rs_per_qtl=close_call_rs_per_qtl,
            track_days=track_days,
            strict_variety=strict_variety,
            min_winning_days=min_winning_days,
            include_full_plan=True,
        )
        if include_track_record and not no_home
        else None
    )

    assumptions.append(
        {
            "about": "prices_are_history",
            "chose": "modal prices are past auction reports, not binding offers — confirm a rate before sending the truck",
            "other": "",
        }
    )

    return {
        "answer_null": False,
        "commodity": commodity,
        "variety_group": vgrp,
        "origin": origin,
        "as_of": as_of.isoformat(),
        "window_start": w_start.isoformat(),
        "window_end": w_end.isoformat(),
        "estimator": estimator,
        "plan": plan_list,
        "loads": loads_detail,
        "plan_total_rs": _num(plan_total_dec),
        "home_total_rs": _num(home_total_dec) if home_total_dec is not None else None,
        "gain_rs": _num(gain_dec) if gain_dec is not None else None,
        "no_home_price": no_home,
        "cap_cost_rs": _num(cap_cost_dec),
        "rule_cost_rs": _num(rule_cost_dec),
        "total_km": _num(best_plan["total_km"]),
        "n_candidates": len(candidates),
        "n_excluded": len(excluded),
        "per_truck": per_truck_away,
        "distance_to_next_best": distance_to_next_best,
        "certificate": certificate,
        "track_record": tr,
        "excluded": excluded,
        "lines": cand_lines,
        "plan_lines": plan_lines,
        "assumptions": assumptions,
        "resolved": resolved,
        "coverage": f"data runs {ds.date_min.isoformat()} to {ds.date_max.isoformat()}; window {w_start.isoformat()} to {w_end.isoformat()}"
        + (" (as_of clamped)" if clamped else ""),
    }


# =============================================================================
# Tool 5: check_trip_quote (SPEC §18.1)
# =============================================================================


def run_check_trip_quote(ds: MandiDataset, args: dict[str, Any]) -> dict[str, Any]:
    commodity_raw = args.get("commodity")
    origin_raw = args.get("origin")
    dest_raw = args.get("destination")
    qty_raw = args.get("quantity_qtl")
    if not commodity_raw or not origin_raw or not dest_raw or qty_raw is None:
        return {
            "answer_null": True,
            "reason": "commodity, origin, destination, and quantity_qtl are required",
            "matched_dates": [],
            "rooms_rs": [],
            "lines": [],
        }

    commodity, err = ds.resolve_commodity(str(commodity_raw))
    if err or commodity is None:
        return {"answer_null": True, "reason": err, "matched_dates": [], "rooms_rs": [], "lines": []}

    origin, oerr = ds.resolve_market(str(origin_raw))
    if oerr or origin is None:
        return {"answer_null": True, "reason": oerr, "matched_dates": [], "rooms_rs": [], "lines": []}

    dest, derr = ds.resolve_market(str(dest_raw))
    if derr or dest is None:
        return {"answer_null": True, "reason": derr, "matched_dates": [], "rooms_rs": [], "lines": []}

    resolved: dict[str, str] = {}
    if commodity != commodity_raw:
        resolved["commodity"] = f"{commodity_raw} -> {commodity}"
    if origin != origin_raw:
        resolved["origin"] = f"{origin_raw} -> {origin}"
    if dest != dest_raw:
        resolved["destination"] = f"{dest_raw} -> {dest}"

    quantity_qtl = _dec(qty_raw)
    if quantity_qtl <= 0:
        return {
            "answer_null": True,
            "reason": "quantity_qtl must be positive",
            "matched_dates": [],
            "rooms_rs": [],
            "lines": [],
        }

    trip_cost_rs_raw = args.get("trip_cost_rs")
    trip_cost_pq_raw = args.get("trip_cost_rs_per_qtl")
    if trip_cost_rs_raw is not None and trip_cost_pq_raw is not None:
        return {
            "answer_null": True,
            "reason": "supply at most one of trip_cost_rs or trip_cost_rs_per_qtl",
            "matched_dates": [],
            "rooms_rs": [],
            "lines": [],
        }
    quote_total: Optional[Decimal] = None
    if trip_cost_rs_raw is not None:
        quote_total = _dec(trip_cost_rs_raw)
    elif trip_cost_pq_raw is not None:
        quote_total = _dec(trip_cost_pq_raw) * quantity_qtl

    strict_variety = bool(args.get("strict_variety", False))
    comm_raw = args.get("commission_pct", None)
    commission_pct = _dec(comm_raw) if comm_raw is not None else DEFAULT_COMMISSION_PCT.get(commodity, Decimal("4"))
    commission_paid_by_seller = bool(args.get("commission_paid_by_seller", False))
    handling_rs_per_qtl = _dec(args.get("handling_rs_per_qtl", 7))
    min_winning_days_raw = args.get("min_winning_days")
    min_winning_days = int(min_winning_days_raw) if min_winning_days_raw is not None else None
    require_break_even_total = bool(args.get("require_break_even_total", False))
    allow_ties = bool(args.get("allow_ties", False))

    assumptions: list[dict[str, str]] = []
    date_to_raw = args.get("date_to")
    date_from_raw = args.get("date_from")
    clamped = False
    if date_to_raw is not None:
        d1 = _parse_date(date_to_raw)
        if d1 > ds.date_max:
            d1 = ds.date_max
            clamped = True
            assumptions.append(
                {"about": "date_to", "chose": f"clamped to {ds.date_max.isoformat()}", "other": ""}
            )
    else:
        d1 = ds.date_max
    if date_from_raw is not None:
        d0 = _parse_date(date_from_raw)
    else:
        d0 = d1 - timedelta(days=6)
    if d0 > d1 or d0 > ds.date_max:
        return {
            "answer_null": True,
            "reason": f"invalid date window {d0.isoformat()} to {d1.isoformat()}",
            "matched_dates": [],
            "rooms_rs": [],
            "lines": [],
            "resolved": resolved,
        }

    # Resolve or auto-pick variety
    variety_raw = args.get("variety")
    if variety_raw is not None and str(variety_raw).strip() != "":
        v_res, verr = ds.resolve_variety(commodity, str(variety_raw))
        if verr or v_res is None:
            return {
                "answer_null": True,
                "reason": verr,
                "matched_dates": [],
                "rooms_rs": [],
                "lines": [],
                "resolved": resolved,
            }
        if v_res != variety_raw:
            resolved["variety"] = f"{variety_raw} -> {v_res}"
        vgrp = _variety_group(commodity, v_res, strict_variety)
    else:
        # Pick variety group with most matched dates between origin and dest in [d0, d1]
        best_vg: Optional[str] = None
        best_cnt = -1
        for vg in sorted({v for _, v, _, _, _, _ in ds._daily_by_comm.get((strict_variety, commodity), [])}):
            ms = ds._daily_idx.get((strict_variety, commodity, vg), {})
            h_ds = {d for d, _, _, _ in ms.get(origin, []) if d0 <= d <= d1}
            a_ds = {d for d, _, _, _ in ms.get(dest, []) if d0 <= d <= d1}
            cnt = len(h_ds & a_ds)
            if cnt > best_cnt or (cnt == best_cnt and (best_vg is None or vg < best_vg)):
                best_cnt = cnt
                best_vg = vg
        if best_vg is None or best_cnt <= 0:
            return {
                "answer_null": True,
                "reason": f"no matched dates between {origin} and {dest} for {commodity} in {d0.isoformat()} to {d1.isoformat()}",
                "matched_dates": [],
                "rooms_rs": [],
                "wins": None,
                "ties": None,
                "losses": None,
                "max_quote_for_k_rs": None,
                "break_even_quote_rs": None,
                "lines": [],
                "resolved": resolved,
            }
        vgrp = best_vg
        assumptions.append(
            {"about": "variety", "chose": f"{vgrp} (most matched dates between {origin} and {dest})", "other": "specify variety"}
        )

    m_series = ds._daily_idx.get((strict_variety, commodity, vgrp), {})
    h_map = {d: (p, lns, rvars) for d, p, lns, rvars in m_series.get(origin, []) if d0 <= d <= d1}
    a_map = {d: (p, lns, rvars) for d, p, lns, rvars in m_series.get(dest, []) if d0 <= d <= d1}

    all_cal_dates = [d0 + timedelta(days=i) for i in range((d1 - d0).days + 1)]
    matched_d = sorted(set(h_map.keys()) & set(a_map.keys()))
    unmatched_d = [d.isoformat() for d in all_cal_dates if d not in set(matched_d)]

    if not matched_d:
        return {
            "answer_null": True,
            "reason": f"no matched dates where both {origin} and {dest} reported {commodity} ({vgrp}) in {d0.isoformat()} to {d1.isoformat()}",
            "matched_dates": [],
            "unmatched_dates": unmatched_d,
            "rooms_rs": [],
            "wins": None,
            "ties": None,
            "losses": None,
            "max_quote_for_k_rs": None,
            "break_even_quote_rs": None,
            "lines": [],
            "resolved": resolved,
        }

    per_date = []
    rooms: list[Decimal] = []
    premiums: list[Decimal] = []
    all_lines: set[int] = set()
    pole_used_at: set[str] = set()

    for d in matched_d:
        hp, hlns, hvars = h_map[d]
        ap, alns, avars = a_map[d]
        if "Pole" in hvars and not strict_variety:
            pole_used_at.add(origin)
        if "Pole" in avars and not strict_variety:
            pole_used_at.add(dest)
        net_h = _net_per_qtl(hp, commission_pct, commission_paid_by_seller, handling_rs_per_qtl)
        net_a = _net_per_qtl(ap, commission_pct, commission_paid_by_seller, handling_rs_per_qtl)
        prem = net_a - net_h
        room = quantity_qtl * prem
        rooms.append(room)
        premiums.append(prem)
        all_lines.update(hlns)
        all_lines.update(alns)
        row_entry: dict[str, Any] = {
            "date": d.isoformat(),
            "home_price_rs_per_qtl": _num(hp),
            "away_price_rs_per_qtl": _num(ap),
            "home_net_rs_per_qtl": _num(net_h),
            "away_net_rs_per_qtl": _num(net_a),
            "room_rs": _num(room),
            "home_lines": hlns,
            "away_lines": alns,
        }
        if quote_total is not None:
            adv = room - quote_total
            row_entry["advantage_rs"] = _num(adv)
            row_entry["outcome"] = "win" if adv > 0 else ("tie" if adv == 0 else "loss")
        per_date.append(row_entry)

    if pole_used_at:
        assumptions.append(
            {
                "about": "variety_grouping",
                "chose": f"counted 'Pole' as 'Red' at {', '.join(sorted(pole_used_at))}",
                "other": "set strict_variety=true to exclude Pole",
            }
        )

    n = len(rooms)
    sum_room = sum(rooms, Decimal(0))
    # A quote is a whole number of rupees, zero or more. If the rooms add up to less than zero, the trips lose
    # money together even at a quote of zero: the break-even rule then has no quote, not a negative one.
    break_even_quote_rs: Optional[int] = None
    if sum_room < 0:
        break_even_state = "impossible"
    else:
        break_even_state = "feasible"
        break_even_quote_rs = _floor_dec(sum_room / Decimal(n))
    median_prem = _median_dec(premiums)

    wins: Optional[int] = None
    ties: Optional[int] = None
    losses: Optional[int] = None
    total_adv: Optional[Decimal] = None
    worst_adv: Optional[Decimal] = None
    best_adv: Optional[Decimal] = None
    passes_min_days: Optional[bool] = None
    passes_break_even: Optional[bool] = None

    if quote_total is not None:
        advs = [r - quote_total for r in rooms]
        wins = sum(1 for a in advs if a > 0)
        ties = sum(1 for a in advs if a == 0)
        losses = sum(1 for a in advs if a < 0)
        total_adv = sum(advs, Decimal(0))
        worst_adv = min(advs)
        best_adv = max(advs)
        if min_winning_days is not None:
            effective_wins = (wins + ties) if allow_ties else wins
            passes_min_days = effective_wins >= min_winning_days
        if require_break_even_total:
            passes_break_even = total_adv >= 0

    max_quote_for_k_rs: Optional[int] = None
    raw_room_k: Optional[Decimal] = None
    k_message: Optional[str] = None
    k_state: Optional[str] = None  # feasible | impossible | short_history | invalid; None when no days rule was asked
    if min_winning_days is not None:
        if min_winning_days <= 0:
            k_message = "min_winning_days must be positive"
            k_state = "invalid"
        elif min_winning_days > n:
            k_message = f"the history has only {n} matched days"
            k_state = "short_history"
        else:
            sorted_rooms = sorted(rooms, reverse=True)
            raw_room_k = sorted_rooms[min_winning_days - 1]
            if allow_ties:
                # "no worse than home": need c <= room_k -> floor(room_k)
                bound_int = _floor_dec(raw_room_k)
                if bound_int < 0:
                    k_message = f"even a free trip fails on fewer than {min_winning_days} days"
                    k_state = "impossible"
                else:
                    max_quote_for_k_rs = bound_int
                    k_state = "feasible"
            else:
                # Strict win ("beat home"): need c < room_k -> ceil(room_k) - 1
                if raw_room_k <= 0:
                    k_message = f"even a free trip wins on fewer than {min_winning_days} days"
                    k_state = "impossible"
                else:
                    max_quote_for_k_rs = _ceil_dec(raw_room_k) - 1
                    k_state = "feasible"

    # The rules that were asked, taken together. A whole-rupee quote "that meets every rule" exists only when
    # each asked rule has a ceiling of its own; then it is the lowest of those ceilings. If any asked rule has
    # none (no quote can meet it, or the history is too short to judge it), there is no combined quote at all.
    asked: list[tuple[Optional[str], Optional[int]]] = []
    if min_winning_days is not None:
        asked.append((k_state, max_quote_for_k_rs))
    if require_break_even_total:
        asked.append((break_even_state, break_even_quote_rs))
    effective_max_quote: Optional[int] = None
    effective_state: Optional[str] = None
    if asked:
        states = [st for st, _ in asked]
        if all(st == "feasible" for st in states):
            effective_state = "feasible"
            effective_max_quote = min(c for _, c in asked if c is not None)
        else:
            for worst in ("invalid", "impossible", "short_history"):
                if worst in states:
                    effective_state = worst
                    break

    return {
        "answer_null": False,
        "commodity": commodity,
        "variety_group": vgrp,
        "origin": origin,
        "destination": dest,
        "quantity_qtl": _num(quantity_qtl),
        "quote_total_rs": _num(quote_total),
        "n_matched": n,
        "matched_dates": [d.isoformat() for d in matched_d],
        "unmatched_dates": unmatched_d,
        "rooms_rs": [_num(r) for r in rooms],
        "sum_rooms_rs": _num(sum_room),
        "wins": wins,
        "ties": ties,
        "losses": losses,
        "total_advantage_rs": _num(total_adv),
        "worst_day_advantage_rs": _num(worst_adv),
        "best_day_advantage_rs": _num(best_adv),
        "min_winning_days": min_winning_days,
        "allow_ties": allow_ties,
        "raw_room_k_rs": _num(raw_room_k),
        "max_quote_for_k_rs": max_quote_for_k_rs,
        "k_message": k_message,
        "k_state": k_state,
        "break_even_quote_rs": break_even_quote_rs,
        "break_even_state": break_even_state,
        "effective_max_quote_rs": effective_max_quote,
        "effective_state": effective_state,
        "passes_min_days": passes_min_days,
        "passes_break_even": passes_break_even,
        "median_premium_rs_per_qtl": _num(median_prem),
        "per_date": per_date,
        "lines": sorted(all_lines),
        "assumptions": assumptions,
        "resolved": resolved,
        "coverage": f"data runs {ds.date_min.isoformat()} to {ds.date_max.isoformat()}; window {d0.isoformat()} to {d1.isoformat()}"
        + (" (date_to clamped)" if clamped else ""),
    }


# =============================================================================
# Estimator Comparison (In-Sample Table + Hold-Out Split Jun-Sep / Oct-Dec)
# =============================================================================


def run_compare_estimators(ds: MandiDataset, args: Optional[dict[str, Any]] = None) -> dict[str, Any]:
    args = args or {}
    pairs = args.get(
        "pairs",
        [
            {"origin": "Lasalgaon", "commodity": "Onion", "variety": "Red"},
            {"origin": "Lasalgaon", "commodity": "Onion", "variety": "Unhali"},
            {"origin": "Yeola", "commodity": "Onion", "variety": "Red"},
            {"origin": "Lasalgaon(Niphad)", "commodity": "Onion", "variety": "Unhali"},
        ],
    )
    cap = _dec(args.get("truck_capacity_qtl", 70))
    cost_km = _dec(args.get("truck_cost_rs_per_km", 80))
    max_km = _dec(args.get("max_km", 150))
    days = int(args.get("days", 7))
    min_rep = int(args.get("min_reporting_days", 4))
    handling = _dec(args.get("handling_rs_per_qtl", 7))
    close_call = _dec(args.get("close_call_rs_per_qtl", 10))
    seller_comm = bool(args.get("commission_paid_by_seller", False))
    strict_variety = bool(args.get("strict_variety", False))

    train_start = _parse_date(args.get("train_start", (ds.date_min + timedelta(days=days)).isoformat()))
    train_end = _parse_date(args.get("train_end", "2026-09-30"))
    test_start = _parse_date(args.get("test_start", "2026-10-01"))
    test_end = _parse_date(args.get("test_end", ds.date_max.isoformat()))

    in_sample_rows = []
    holdout_rows = []

    for p in pairs:
        orig, oerr = ds.resolve_market(p["origin"])
        comm, cerr = ds.resolve_commodity(p.get("commodity", "Onion"))
        if oerr or cerr or orig is None or comm is None:
            continue
        vgrp = _variety_group(comm, p["variety"], strict_variety)
        comm_pct = DEFAULT_COMMISSION_PCT.get(comm, Decimal("4"))

        # Full in-sample (t >= date_min + days .. date_max)
        res_l = run_track_record(
            ds, comm, vgrp, orig, ds.date_max, cap, cap, cost_km, max_km, None, Decimal(0),
            comm_pct, seller_comm, handling, days, min_rep, "latest", close_call,
            track_days=None, strict_variety=strict_variety, include_full_plan=False,
        )
        res_m = run_track_record(
            ds, comm, vgrp, orig, ds.date_max, cap, cap, cost_km, max_km, None, Decimal(0),
            comm_pct, seller_comm, handling, days, min_rep, "median", close_call,
            track_days=None, strict_variety=strict_variety, include_full_plan=False,
        )
        in_sample_rows.append(
            {
                "origin": orig,
                "commodity": comm,
                "variety_group": vgrp,
                "decision_days": res_l["decision_days"],
                "latest_mean_rs_per_qtl": res_l["mean_gain_all_rs_per_qtl"],
                "median_mean_rs_per_qtl": res_m["mean_gain_all_rs_per_qtl"],
                "latest_median_regret_rs_per_qtl": res_l["median_regret_all_rs_per_qtl"],
                "median_median_regret_rs_per_qtl": res_m["median_regret_all_rs_per_qtl"],
                "latest_winner": (
                    res_l["mean_gain_all_rs_per_qtl"] > res_m["mean_gain_all_rs_per_qtl"]
                    if res_l["mean_gain_all_rs_per_qtl"] is not None and res_m["mean_gain_all_rs_per_qtl"] is not None
                    else None
                ),
            }
        )

        # Hold-out split: train (Jun-Sep) and test (Oct-Dec)
        tr_l = run_track_record(
            ds, comm, vgrp, orig, train_end, cap, cap, cost_km, max_km, None, Decimal(0),
            comm_pct, seller_comm, handling, days, min_rep, "latest", close_call,
            track_days=None, strict_variety=strict_variety,
            start_date_override=train_start, include_full_plan=False,
        )
        tr_m = run_track_record(
            ds, comm, vgrp, orig, train_end, cap, cap, cost_km, max_km, None, Decimal(0),
            comm_pct, seller_comm, handling, days, min_rep, "median", close_call,
            track_days=None, strict_variety=strict_variety,
            start_date_override=train_start, include_full_plan=False,
        )
        te_l = run_track_record(
            ds, comm, vgrp, orig, test_end, cap, cap, cost_km, max_km, None, Decimal(0),
            comm_pct, seller_comm, handling, days, min_rep, "latest", close_call,
            track_days=None, strict_variety=strict_variety,
            start_date_override=test_start, include_full_plan=False,
        )
        te_m = run_track_record(
            ds, comm, vgrp, orig, test_end, cap, cap, cost_km, max_km, None, Decimal(0),
            comm_pct, seller_comm, handling, days, min_rep, "median", close_call,
            track_days=None, strict_variety=strict_variety,
            start_date_override=test_start, include_full_plan=False,
        )
        # Selection rule from design-best §6: change default to latest only if latest beats median by > Rs 5/q
        train_chosen = None
        if tr_l["mean_gain_all_rs_per_qtl"] is not None and tr_m["mean_gain_all_rs_per_qtl"] is not None:
            diff = tr_l["mean_gain_all_rs_per_qtl"] - tr_m["mean_gain_all_rs_per_qtl"]
            train_chosen = "latest" if diff > 5.0 else "median"

        holdout_rows.append(
            {
                "origin": orig,
                "commodity": comm,
                "variety_group": vgrp,
                "train_period": f"{train_start.isoformat()}..{train_end.isoformat()}",
                "train_decision_days": tr_l["decision_days"],
                "train_latest_mean_rs_per_qtl": tr_l["mean_gain_all_rs_per_qtl"],
                "train_median_mean_rs_per_qtl": tr_m["mean_gain_all_rs_per_qtl"],
                "train_chosen_by_rs5_rule": train_chosen,
                "test_period": f"{test_start.isoformat()}..{test_end.isoformat()}",
                "test_decision_days": te_l["decision_days"],
                "test_latest_mean_rs_per_qtl": te_l["mean_gain_all_rs_per_qtl"],
                "test_median_mean_rs_per_qtl": te_m["mean_gain_all_rs_per_qtl"],
                "test_winner": (
                    "latest"
                    if (
                        te_l["mean_gain_all_rs_per_qtl"] is not None
                        and te_m["mean_gain_all_rs_per_qtl"] is not None
                        and te_l["mean_gain_all_rs_per_qtl"] > te_m["mean_gain_all_rs_per_qtl"]
                    )
                    else ("median" if te_l["mean_gain_all_rs_per_qtl"] is not None else None)
                ),
            }
        )

    return {
        "answer_null": False,
        "in_sample": in_sample_rows,
        "hold_out": holdout_rows,
    }


# =============================================================================
# Public API: check(tool, args) -> dict
# =============================================================================


def check(
    tool: str,
    args: Optional[dict[str, Any]] = None,
    *,
    dataset: Optional[MandiDataset] = None,
    data_dir: Path | str = DEFAULT_DATA_DIR,
) -> dict[str, Any]:
    """Recompute the exact answer for any Mandi Desk tool independently."""
    ds = dataset if dataset is not None else load_dataset(data_dir)
    args = dict(args or {})
    t = str(tool).strip().lower()

    if t == "dataset_info":
        return run_dataset_info(ds, args)
    if t == "get_prices":
        return run_get_prices(ds, args)
    if t == "compare_prices":
        return run_compare_prices(ds, args)
    if t == "plan_trucks":
        return run_plan_trucks(ds, args)
    if t == "check_trip_quote":
        return run_check_trip_quote(ds, args)
    if t == "compare_estimators":
        return run_compare_estimators(ds, args)
    if t == "track_record":
        commodity, cerr = ds.resolve_commodity(str(args.get("commodity", "Onion")))
        origin, oerr = ds.resolve_market(str(args.get("origin", "Lasalgaon")))
        if cerr or oerr or commodity is None or origin is None:
            return {"answer_null": True, "reason": cerr or oerr}
        strict = bool(args.get("strict_variety", False))
        vgrp = _variety_group(commodity, str(args.get("variety", "Red")), strict)
        as_of = _parse_date(args["as_of"]) if args.get("as_of") else ds.date_max
        qty = _dec(args.get("quantity_qtl", args.get("truck_capacity_qtl", 70)))
        cap = _dec(args.get("truck_capacity_qtl", 70))
        cost_km = _dec(args.get("truck_cost_rs_per_km", 80))
        max_km = _dec(args.get("max_km", 150))
        cap_lim = int(args["max_trucks_per_mandi"]) if args.get("max_trucks_per_mandi") is not None else None
        home_km = _dec(args.get("home_km", 0))
        comm_pct = _dec(args["commission_pct"]) if args.get("commission_pct") is not None else DEFAULT_COMMISSION_PCT.get(commodity, Decimal("4"))
        seller_comm = bool(args.get("commission_paid_by_seller", False))
        handling = _dec(args.get("handling_rs_per_qtl", 7))
        days = int(args.get("days", 7))
        min_rep = int(args.get("min_reporting_days", 4))
        estimator = str(args.get("estimator", "latest")).strip().lower()
        close_call = _dec(args.get("close_call_rs_per_qtl", 10))
        track_days = int(args["track_days"]) if args.get("track_days") is not None else 60
        start_ov = _parse_date(args["start_date"]) if args.get("start_date") else None
        min_win = int(args["min_winning_days"]) if args.get("min_winning_days") is not None else None
        out = run_track_record(
            ds, commodity, vgrp, origin, as_of, qty, cap, cost_km, max_km, cap_lim, home_km,
            comm_pct, seller_comm, handling, days, min_rep, estimator, close_call,
            track_days, strict, min_winning_days=min_win, start_date_override=start_ov,
            include_full_plan=bool(args.get("include_full_plan", True)),
        )
        out["answer_null"] = False
        return out

    raise ValueError(f"Unknown tool: {tool}")


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Independent Mandi Desk reference checker (pandas + stdlib)")
    parser.add_argument(
        "tool",
        choices=[
            "dataset_info",
            "get_prices",
            "compare_prices",
            "plan_trucks",
            "check_trip_quote",
            "track_record",
            "compare_estimators",
        ],
    )
    parser.add_argument("--json", dest="json_args", default="{}", help="JSON object of tool arguments")
    parser.add_argument("--data-dir", default=str(DEFAULT_DATA_DIR), help="Path to data directory")
    parser.add_argument("--pretty", action="store_true", help="Pretty-print JSON output")
    ns = parser.parse_args(argv)

    args = json.loads(ns.json_args)
    if not isinstance(args, dict):
        print("Error: --json must decode to a JSON object", file=sys.stderr)
        return 2
    res = check(ns.tool, args, data_dir=ns.data_dir)
    if hasattr(sys.stdout, "reconfigure"):
        try:
            sys.stdout.reconfigure(encoding="utf-8")
        except Exception:
            pass
    text = (
        json.dumps(res, indent=2, ensure_ascii=False)
        if ns.pretty
        else json.dumps(res, ensure_ascii=False)
    )
    try:
        print(text)
    except UnicodeEncodeError:
        print(
            json.dumps(res, indent=2, ensure_ascii=True)
            if ns.pretty
            else json.dumps(res, ensure_ascii=True)
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
