"""Independent implementation of SPEC §8, §17, and §18.3 number & entity check.

Verifies a chat reply string against tool facts:
- Number + [Xn] citation within 40 chars in the same clause -> verified (green) or mismatch (red)
- Unknown [Xn] -> unknown_id ([?] in red)
- Bare [Xn] -> rendered with formatted fact value
- Uncited numbers -> ignored if date or in user_question; neutral 'not_cited' if matching a
  fact value (SPEC §17); 'not_from_data' (red) otherwise. Only fact['value'] validates —
  never line numbers or row counts.
- Supports Devanagari digits, Indian lakh/crore grouping, lakh/लाख/crore/करोड़ multipliers,
  and 'about'/'लगभग' within 1% (§18.3).
- Entity check (§18.3): if a fact has entity=<mandi> (not 'plan'), and the clause names a
  different mandi (English or Devanagari alias) without naming the fact's own mandi, flags
  entity_mismatch.
"""

from __future__ import annotations

from collections import defaultdict
import csv
from decimal import Decimal
import math
from pathlib import Path
import re
from typing import Any, Optional
import unicodedata

DEFAULT_DATA_DIR = Path(__file__).resolve().parent.parent / "data"

DEVANAGARI_TO_ASCII = str.maketrans("०१२३४५६७८९", "0123456789")

# Citation tokens like [A1], [B12]
CITATION_RE = re.compile(r"\[([A-Z]\d+)\]")

# Months in English + Hindi/Marathi
_MONTHS = (
    r"jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|"
    r"jul(?:y)?|aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?|"
    r"जनवरी|फ़रवरी|फरवरी|मार्च|अप्रैल|एप्रिल|मई|मे|जून|जुलाई|जुलै|"
    r"अगस्त|ऑगस्ट|सितंबर|सप्टेंबर|अक्टूबर|ऑक्टोबर|नवंबर|नोव्हेंबर|दिसंबर|डिसेंबर"
)

DATE_PATTERNS = [
    # ISO YYYY-MM-DD
    re.compile(r"\b\d{4}-\d{1,2}-\d{1,2}\b"),
    # DD/MM/YYYY or DD-MM-YYYY
    re.compile(r"\b\d{1,2}[/-]\d{1,2}[/-]\d{2,4}\b"),
    # Range + Month (+ optional year): "5 to 11 Dec 2026", "5–11 Dec", "5 से 11 दिसंबर"
    re.compile(
        rf"(?<!\d)\d{{1,2}}\s*(?:to|–|-|—|से|ते)\s*\d{{1,2}}\s+(?:{_MONTHS})\.?(?:\s*,?\s*\d{{4}})?",
        re.IGNORECASE,
    ),
    # Day Month (Year): "10 Dec 2026", "10 दिसंबर 2026", "10 Dec"
    re.compile(
        rf"(?<!\d)\d{{1,2}}(?:st|nd|rd|th)?\s+(?:{_MONTHS})\.?(?:\s*,?\s*\d{{4}})?",
        re.IGNORECASE,
    ),
    # Month Day (, Year): "Dec 10, 2026", "December 10"
    re.compile(
        rf"(?:{_MONTHS})\.?\s+\d{{1,2}}(?:st|nd|rd|th)?(?:\s*,?\s*\d{{4}})?",
        re.IGNORECASE,
    ),
    # Month Year: "December 2026", "Nov 2026"
    re.compile(
        rf"(?:{_MONTHS})\.?\s+\d{{4}}",
        re.IGNORECASE,
    ),
    # "in 2026", "of 2026"
    re.compile(r"\b(?:in|of)\s+(?:19|20)\d{2}\b", re.IGNORECASE),
]

# Approximation qualifiers immediately before a number
APPROX_RE = re.compile(
    r"(?:about|around|roughly|approx\.?|approximately|nearly|~|≈|लगभग|सुमारे|करीब|आसपास|अंदाजे)\s*$",
    re.IGNORECASE,
)

# Number pattern (on ASCII-digit-normalized text):
# Matches optional sign/currency, Indian or Western grouped number or plain decimal,
# and optional scale word (lakh/crore/thousand in English or Devanagari).
_NUM_CORE = (
    r"(?:"
    r"\d{1,2}(?:,\d{2})*,\d{3}(?:\.\d+)?"  # Indian grouping: 1,88,100 or 1,25,00,000
    r"|\d{1,3}(?:,\d{3})+(?:\.\d+)?"       # Western grouping: 26,354 or 188,100
    r"|\d+(?:\.\d+)?"                       # Plain integer or decimal
    r")"
)
_SCALE_WORD = (
    r"(?:\s*(?P<scale>crores?|crore|cr\b|करोड़|करोड|कोटी|lakhs?|lakh|lacs?|lac|लाख|thousands?|thousand|हज़ार|हजार))?"
)

NUMBER_RE = re.compile(
    rf"(?P<prefix>(?:(?P<sign1>[+\-−])\s*)?(?P<curr>₹|Rs\.?\s*|INR\s*)?(?:(?P<sign2>[+\-−])\s*)?)"
    rf"(?P<num>{_NUM_CORE})"
    rf"{_SCALE_WORD}",
    re.IGNORECASE,
)

SCALE_FACTORS = {
    "crore": Decimal("10000000"),
    "crores": Decimal("10000000"),
    "cr": Decimal("10000000"),
    "करोड़": Decimal("10000000"),
    "करोड": Decimal("10000000"),
    "कोटी": Decimal("10000000"),
    "lakh": Decimal("100000"),
    "lakhs": Decimal("100000"),
    "lac": Decimal("100000"),
    "lacs": Decimal("100000"),
    "लाख": Decimal("100000"),
    "thousand": Decimal("1000"),
    "thousands": Decimal("1000"),
    "हज़ार": Decimal("1000"),
    "हजार": Decimal("1000"),
}


def format_indian_number(val: float | int | Decimal) -> str:
    """Format a number using Indian grouping (e.g., 188100 -> 1,88,100, -2000 -> −2,000)."""
    d = val if isinstance(val, Decimal) else Decimal(str(val))
    neg = d < 0
    d = abs(d)
    if d == d.to_integral_value():
        int_str = str(int(d))
        frac_str = ""
    else:
        s = format(d.normalize(), "f")
        if "." in s:
            int_str, frac_str = s.split(".", 1)
            frac_str = "." + frac_str
        else:
            int_str, frac_str = s, ""
    if len(int_str) <= 3:
        grouped = int_str
    else:
        last3 = int_str[-3:]
        rest = int_str[:-3]
        parts = []
        while len(rest) > 2:
            parts.append(rest[-2:])
            rest = rest[:-2]
        if rest:
            parts.append(rest)
        parts.reverse()
        grouped = ",".join(parts) + "," + last3
    return ("−" if neg else "") + grouped + frac_str


def format_fact_value(value: Any, unit: Optional[str] = None) -> str:
    """Format a fact's value according to design-best §8 rendering rules."""
    if unit == "date" or isinstance(value, str):
        return str(value)
    d = Decimal(str(value))
    neg = d < 0
    abs_s = format_indian_number(abs(d))
    sign = "−" if neg else ""
    if unit == "rs_per_qtl":
        return f"{sign}₹{abs_s}/qtl"
    if unit == "rs":
        return f"{sign}₹{abs_s}"
    if unit == "km":
        return f"{sign}{abs_s} km"
    if unit == "qtl":
        return f"{sign}{abs_s} qtl"
    if unit == "days":
        return f"{sign}{abs_s} days"
    if unit == "pct":
        return f"{sign}{abs_s}%"
    return f"{sign}{abs_s}"


def _find_date_spans(norm_text: str) -> list[tuple[int, int]]:
    spans: list[tuple[int, int]] = []
    for pat in DATE_PATTERNS:
        for m in pat.finditer(norm_text):
            spans.append((m.start(), m.end()))
    return spans


def _overlaps_any(start: int, end: int, spans: list[tuple[int, int]]) -> bool:
    for s, e in spans:
        if start < e and end > s:
            return True
    return False


def _clause_bounds(norm_text: str) -> list[tuple[int, int]]:
    """Split text into sentence/clause spans.
    Splits on '.', ';', '!', '?', '\\n', '।' while avoiding decimal points (3.5) and 'Rs.' / 'approx.'.
    """
    splits = [0]
    n = len(norm_text)
    i = 0
    while i < n:
        ch = norm_text[i]
        if ch in ";!?\n।":
            splits.append(i + 1)
        elif ch == ".":
            prev_ch = norm_text[i - 1] if i > 0 else ""
            next_ch = norm_text[i + 1] if i + 1 < n else ""
            # Decimal point
            if prev_ch.isdigit() and next_ch.isdigit():
                i += 1
                continue
            # Common abbreviations Rs. / approx.
            prefix = norm_text[max(0, i - 6) : i].lower()
            if prefix.endswith("rs") or prefix.endswith("approx"):
                i += 1
                continue
            splits.append(i + 1)
        i += 1
    splits.append(n)
    bounds = []
    for a, b in zip(splits, splits[1:]):
        if a < b:
            bounds.append((a, b))
    return bounds or [(0, n)]


def _extract_numbers(
    orig_text: str,
    citation_spans: list[tuple[int, int]],
    date_spans: list[tuple[int, int]],
) -> list[dict[str, Any]]:
    """Extract all numeric tokens (outside citation tags and date spans)."""
    norm = unicodedata.normalize("NFC", orig_text).translate(DEVANAGARI_TO_ASCII)
    tokens: list[dict[str, Any]] = []

    for m in NUMBER_RE.finditer(norm):
        num_start, num_end = m.start("num"), m.end("num")
        full_start, full_end = m.start(), m.end()

        # Skip numbers inside citation tokens like [A2]
        if _overlaps_any(num_start, num_end, citation_spans):
            continue

        # Skip numbers inside dates unless preceded by an explicit currency symbol
        curr = (m.group("curr") or "").strip()
        if not curr and _overlaps_any(num_start, num_end, date_spans):
            continue

        # Do not match numbers glued inside an alphanumeric identifier (e.g. A2, v1, x3)
        if num_start > 0 and not curr and not m.group("sign1") and not m.group("sign2"):
            prev_c = norm[num_start - 1]
            if prev_c.isalpha() or prev_c == "_":
                continue

        # Reject malformed comma fragments where digits continue directly across a comma
        # (e.g. "1,23" is neither valid Indian nor Western grouping; do not split into 1 and 23).
        if (
            num_end < len(norm)
            and norm[num_end] == ","
            and num_end + 1 < len(norm)
            and norm[num_end + 1].isdigit()
        ):
            continue
        if (
            num_start >= 2
            and norm[num_start - 1] == ","
            and norm[num_start - 2].isdigit()
            and not curr
            and not m.group("sign1")
            and not m.group("sign2")
        ):
            continue

        # Determine whether sign1 or sign2 is a real sign vs a range hyphen (e.g. "5-11" or "A-2")
        sign_str = ""
        eff_start = num_start
        if curr:
            eff_start = m.start("curr")
        sign1 = m.group("sign1")
        sign2 = m.group("sign2")
        if sign2:
            # Sign directly before digits (possibly after ₹): always real if preceded by curr or delimiter
            s2_idx = m.start("sign2")
            before_s2 = norm[s2_idx - 1] if s2_idx > 0 else " "
            if curr or before_s2 in " \t\n([:=,₹/" or s2_idx == 0:
                sign_str = "-" if sign2 in ("-", "−") else "+"
                eff_start = min(eff_start, s2_idx)
        elif sign1:
            s1_idx = m.start("sign1")
            before_s1 = norm[s1_idx - 1] if s1_idx > 0 else " "
            if before_s1 in " \t\n([:=,/" or s1_idx == 0:
                sign_str = "-" if sign1 in ("-", "−") else "+"
                eff_start = min(eff_start, s1_idx)

        raw_num = m.group("num").replace(",", "")
        val = Decimal(raw_num)
        scale_raw = (m.group("scale") or "").strip().lower()
        if scale_raw:
            val *= SCALE_FACTORS[scale_raw]
        if sign_str == "-":
            val = -val

        # Check for approximation qualifier immediately before eff_start (same clause, <= 20 chars)
        lookback = norm[max(0, eff_start - 20) : eff_start]
        is_approx = bool(APPROX_RE.search(lookback))

        tokens.append(
            {
                "start": eff_start,
                "end": full_end,
                "raw": orig_text[eff_start:full_end],
                "value": val,
                "has_currency": bool(curr),
                "is_approx": is_approx,
                "scale": scale_raw or None,
            }
        )

    return tokens


def _values_match(typed: Decimal, fact_val: Decimal, is_approx: bool) -> bool:
    if is_approx:
        if fact_val == 0:
            return abs(typed) <= Decimal("1e-6")
        return abs(typed - fact_val) <= Decimal("0.01") * abs(fact_val)
    return abs(typed - fact_val) <= Decimal("1e-6")


def load_mandi_aliases(data_dir: Path | str = DEFAULT_DATA_DIR) -> dict[str, set[str]]:
    """Build mapping canonical_mandi -> set of all names/aliases (English & Devanagari)."""
    d = Path(data_dir)
    out: dict[str, set[str]] = defaultdict(set)
    markets_p = d / "markets.csv"
    aliases_p = d / "aliases.csv"
    if markets_p.exists():
        with markets_p.open("r", encoding="utf-8", newline="") as f:
            for row in csv.DictReader(f):
                mandi = unicodedata.normalize("NFC", row["mandi"]).strip()
                market = unicodedata.normalize("NFC", row["market"]).strip()
                out[mandi].add(mandi)
                out[mandi].add(market)
    if aliases_p.exists():
        with aliases_p.open("r", encoding="utf-8", newline="") as f:
            for row in csv.DictReader(f):
                if row["kind"].strip().lower() == "market":
                    can = unicodedata.normalize("NFC", row["canonical"]).strip()
                    al = unicodedata.normalize("NFC", row["alias"]).strip()
                    out[can].add(al)
    return dict(out)


def _is_word_char(ch: str) -> bool:
    """True for Unicode letters, combining marks (Devanagari matras!), and digits."""
    if not ch:
        return False
    return unicodedata.category(ch)[0] in ("L", "M", "N")


_MARATHI_SUFFIXES = ("मध्ये", "मधून", "कडून", "पर्यंत", "ला", "चा", "ची", "चे", "च्या")


def _find_mentioned_mandis(clause: str, mandi_aliases: dict[str, set[str]]) -> set[str]:
    """Find all canonical mandis named in `clause` using longest-match-first and
    Unicode-aware boundaries (properly handling Devanagari combining marks / matras
    and Marathi agglutinative case suffixes like नाशिकला, सिन्नरमध्ये).
    """
    if not mandi_aliases:
        return set()
    clause_nfc = unicodedata.normalize("NFC", clause)
    clause_l = clause_nfc.lower()
    n_cl = len(clause_l)

    pairs: list[tuple[str, str]] = []
    for can, names in mandi_aliases.items():
        for nm in names:
            nl = unicodedata.normalize("NFC", nm).strip().lower()
            if len(nl) >= 2:
                pairs.append((nl, can))
    pairs.sort(key=lambda x: (-len(x[0]), x[1]))

    matched_spans: list[tuple[int, int]] = []
    found: set[str] = set()

    for alias_l, can in pairs:
        is_devanagari = any("\u0900" <= ch <= "\u097f" for ch in alias_l)
        start_pos = 0
        alen = len(alias_l)
        while True:
            idx = clause_l.find(alias_l, start_pos)
            if idx == -1:
                break
            s, e = idx, idx + alen
            start_pos = idx + 1
            if _overlaps_any(s, e, matched_spans):
                continue
            left_ok = (s == 0) or (not _is_word_char(clause_l[s - 1]))
            if not left_ok:
                continue
            right_ok = (e == n_cl) or (not _is_word_char(clause_l[e]))
            if not right_ok and is_devanagari:
                # Allow Marathi postpositions directly attached to Devanagari mandi name
                rest = clause_l[e:]
                for suf in _MARATHI_SUFFIXES:
                    if rest.startswith(suf):
                        e2 = e + len(suf)
                        if e2 == n_cl or not _is_word_char(clause_l[e2]):
                            right_ok = True
                            e = e2
                            break
            if right_ok:
                matched_spans.append((s, e))
                found.add(can)
    return found


def verify_reply(
    reply: str,
    facts: dict[str, dict[str, Any]],
    user_question: str = "",
    mandi_aliases: Optional[dict[str, set[str]]] = None,
) -> dict[str, Any]:
    """Verify every citation and number in `reply` against `facts` (SPEC §8, §17, §18.3)."""
    reply_nfc = unicodedata.normalize("NFC", reply)
    reply_norm = reply_nfc.translate(DEVANAGARI_TO_ASCII)

    # Extract user question numbers (dates ignored)
    uq_nfc = unicodedata.normalize("NFC", user_question)
    uq_norm = uq_nfc.translate(DEVANAGARI_TO_ASCII)
    uq_dates = _find_date_spans(uq_norm)
    uq_nums = _extract_numbers(uq_nfc, [], uq_dates)
    user_values: list[Decimal] = [t["value"] for t in uq_nums]

    # Locate citations and dates in reply
    cit_matches = list(CITATION_RE.finditer(reply_norm))
    cit_spans = [(m.start(), m.end()) for m in cit_matches]
    date_spans = _find_date_spans(reply_norm)
    clauses = _clause_bounds(reply_norm)

    num_tokens = _extract_numbers(reply_nfc, cit_spans, date_spans)
    consumed_num_indices: set[int] = set()

    # Numeric fact values ONLY (never lines or counts!)
    numeric_facts: list[tuple[str, Decimal]] = []
    for fid, fobj in facts.items():
        if fobj.get("unit") == "date":
            continue
        val = fobj.get("value")
        if isinstance(val, (int, float, Decimal)) and not isinstance(val, bool):
            numeric_facts.append((fid, Decimal(str(val))))

    def _clause_for_pos(pos: int) -> tuple[int, int]:
        for cs, ce in clauses:
            if cs <= pos < ce:
                return cs, ce
        return clauses[-1]

    citation_results: list[dict[str, Any]] = []
    replacements: list[tuple[int, int, str]] = []  # for rendered_text

    prev_cit_end = 0
    for cm in cit_matches:
        fid = cm.group(1)
        c_start, c_end = cm.start(), cm.end()
        cs, ce = _clause_for_pos(c_start)
        clause_text = reply_nfc[cs:ce]

        # Look back within same clause, not crossing previous citation, within 40 chars
        clause_floor = max(cs, prev_cit_end)
        prev_cit_end = c_end

        if fid not in facts:
            citation_results.append(
                {
                    "fact_id": fid,
                    "span": [c_start, c_end],
                    "status": "unknown_id",
                    "message": f"[?] unknown fact id {fid}",
                }
            )
            replacements.append((c_start, c_end, "[?]"))
            continue

        fobj = facts[fid]
        f_unit = fobj.get("unit")
        f_val_raw = fobj.get("value")
        f_entity = fobj.get("entity")
        formatted = format_fact_value(f_val_raw, f_unit)

        # Find nearest unconsumed numeric token ending within 40 chars before [Xn] in same clause
        bound_idx: Optional[int] = None
        for idx_t, tok in enumerate(num_tokens):
            if idx_t in consumed_num_indices:
                continue
            if tok["start"] >= clause_floor and tok["end"] <= c_start and (c_start - tok["end"]) <= 40:
                bound_idx = idx_t  # keep last (closest to citation)

        # Entity check (§18.3)
        entity_mismatch_msg: Optional[str] = None
        if f_entity and str(f_entity).lower() != "plan" and mandi_aliases:
            mentioned = _find_mentioned_mandis(clause_text, mandi_aliases)
            if mentioned and f_entity not in mentioned:
                entity_mismatch_msg = f"cited fact is about {f_entity}"

        if bound_idx is not None and f_unit != "date" and isinstance(f_val_raw, (int, float, Decimal)) and not isinstance(f_val_raw, bool):
            tok = num_tokens[bound_idx]
            consumed_num_indices.add(bound_idx)
            f_dec = Decimal(str(f_val_raw))
            matches = _values_match(tok["value"], f_dec, tok["is_approx"])
            if not matches:
                citation_results.append(
                    {
                        "fact_id": fid,
                        "span": [tok["start"], c_end],
                        "typed_raw": tok["raw"],
                        "typed_value": float(tok["value"]),
                        "fact_value": float(f_dec),
                        "is_approx": tok["is_approx"],
                        "status": "mismatch",
                        "message": f"does not match [{fid}] = {formatted}",
                    }
                )
            elif entity_mismatch_msg is not None:
                citation_results.append(
                    {
                        "fact_id": fid,
                        "span": [tok["start"], c_end],
                        "typed_raw": tok["raw"],
                        "typed_value": float(tok["value"]),
                        "fact_value": float(f_dec),
                        "is_approx": tok["is_approx"],
                        "status": "entity_mismatch",
                        "entity": f_entity,
                        "message": entity_mismatch_msg,
                    }
                )
            else:
                citation_results.append(
                    {
                        "fact_id": fid,
                        "span": [tok["start"], c_end],
                        "typed_raw": tok["raw"],
                        "typed_value": float(tok["value"]),
                        "fact_value": float(f_dec),
                        "is_approx": tok["is_approx"],
                        "status": "verified",
                        "message": "ok",
                    }
                )
        else:
            # Bare citation [Xn] -> render formatted value
            status = "entity_mismatch" if entity_mismatch_msg is not None else "bare_rendered"
            citation_results.append(
                {
                    "fact_id": fid,
                    "span": [c_start, c_end],
                    "rendered": formatted,
                    "status": status,
                    "entity": f_entity,
                    "message": entity_mismatch_msg or "rendered bare citation",
                }
            )
            replacements.append((c_start, c_end, formatted))

    # Inspect remaining (uncited / stray) numeric tokens
    stray_results: list[dict[str, Any]] = []
    for idx_t, tok in enumerate(num_tokens):
        if idx_t in consumed_num_indices:
            continue
        val = tok["value"]

        # Ignore numbers present in user_question
        if any(abs(val - uv) <= Decimal("1e-6") for uv in user_values):
            stray_results.append(
                {
                    "span": [tok["start"], tok["end"]],
                    "raw": tok["raw"],
                    "value": float(val),
                    "status": "user_number",
                    "message": "from user question",
                }
            )
            continue

        # Check against fact VALUES only (SPEC §8 + §17 neutral 'not cited' style)
        matched_fids = [
            fid for fid, fdec in numeric_facts if _values_match(val, fdec, tok["is_approx"])
        ]
        if matched_fids:
            stray_results.append(
                {
                    "span": [tok["start"], tok["end"]],
                    "raw": tok["raw"],
                    "value": float(val),
                    "matched_fact_ids": matched_fids,
                    "status": "uncited_match",
                    "message": "not cited (matches fact value; shown in neutral style)",
                }
            )
        else:
            stray_results.append(
                {
                    "span": [tok["start"], tok["end"]],
                    "raw": tok["raw"],
                    "value": float(val),
                    "status": "not_from_data",
                    "message": "not from the data",
                }
            )

    # Apply replacements for bare citations and unknown ids (from right to left)
    rendered = reply_nfc
    for s, e, rep in sorted(replacements, key=lambda x: -x[0]):
        rendered = rendered[:s] + rep + rendered[e:]

    errors = [
        c for c in citation_results if c["status"] in ("mismatch", "unknown_id", "entity_mismatch")
    ] + [s for s in stray_results if s["status"] == "not_from_data"]

    return {
        "ok": len(errors) == 0,
        "rendered_text": rendered,
        "citations": citation_results,
        "stray_numbers": stray_results,
        "error_count": len(errors),
        "errors": errors,
        "counts": {
            "verified": sum(1 for c in citation_results if c["status"] == "verified"),
            "bare_rendered": sum(1 for c in citation_results if c["status"] == "bare_rendered"),
            "mismatch": sum(1 for c in citation_results if c["status"] == "mismatch"),
            "unknown_id": sum(1 for c in citation_results if c["status"] == "unknown_id"),
            "entity_mismatch": sum(1 for c in citation_results if c["status"] == "entity_mismatch"),
            "user_number": sum(1 for s in stray_results if s["status"] == "user_number"),
            "uncited_match": sum(1 for s in stray_results if s["status"] == "uncited_match"),
            "not_from_data": sum(1 for s in stray_results if s["status"] == "not_from_data"),
        },
    }
