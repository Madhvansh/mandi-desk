"""The number check: every figure in a reply is matched to the data before the user sees it (SPEC §8, §18.3).

- A figure followed by a citation [A3] must equal fact A3, at the precision it was written
  ("₹3.51 lakh" means 3,51,000 ± 500; "about"/"लगभग" allows 1%). Units must agree:
  a rupee figure can never be validated by a count or a line number.
- A bare [A3] gets the fact's value inserted.
- Any other figure is neutral if it equals a fact value ("not cited"), ignored if it is the
  user's own number, a date or a truck ordinal, and red ("not from the data") otherwise.
- The entity check: a citation whose clause names a different mandi than the fact's own is red.
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field

DEV = str.maketrans("०१२३४५६७८९", "0123456789")
CITE = re.compile(r"\[([A-Z]{1,2})(\d{1,3})\]")
NUM = re.compile(
    r"(?P<cur>₹|Rs\.?\s?|INR\s?|रु\.?\s?|रुपये\s?)?"
    r"(?P<num>(?<![\w.])\d{1,3}(?:,\d{2,3})+(?:\.\d+)?|(?<![\w.,])\d+(?:\.\d+)?)"
    r"(?P<scale>\s?(?:lakh|lac|लाख|crore|cr|करोड़|करोड|k\b|thousand|हज़ार|हजार))?"
    r"(?P<unit>\s?(?:/\s?(?:qtl|quintal|q)\b|per\s+(?:quintal|qtl)|प्रति\s?क्विंटल|/क्विंटल|qtl|quintals?|क्विंटल|km|किमी|कि\.मी\.|%|days?|दिन|दिवस))?",
    re.IGNORECASE)
SCALE = {"lakh": 1e5, "lac": 1e5, "लाख": 1e5, "crore": 1e7, "cr": 1e7, "करोड़": 1e7, "करोड": 1e7,
         "k": 1e3, "thousand": 1e3, "हज़ार": 1e3, "हजार": 1e3}
ABOUT = re.compile(r"(about|around|approx\w*|roughly|nearly|almost|~|लगभग|करीब|सुमारे|जवळपास)\s*$", re.IGNORECASE)
MONTHS = r"(jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec|january|february|march|april|june|july|august|september|october|november|december|जनवरी|फरवरी|मार्च|अप्रैल|मई|जून|जुलाई|अगस्त|सितंबर|अक्टूबर|नवंबर|दिसंबर|जानेवारी|फेब्रुवारी|एप्रिल|मे|जुलै|ऑगस्ट|सप्टेंबर|ऑक्टोबर|नोव्हेंबर|डिसेंबर)"
DATEISH = re.compile(rf"^\s*{MONTHS}\b|^\s*[-/]\d", re.IGNORECASE)
DATE_BEFORE = re.compile(rf"{MONTHS}\.?\s*$", re.IGNORECASE)
DAY_LIST = re.compile(rf"(?:\s*,\s*\d{{1,2}})*\s*,?\s*(?:and|&|or|to|और|व|आणि|ते|से|तथा)\s*\d{{1,2}}\s*{MONTHS}",
                      re.IGNORECASE)
ORDINAL_BEFORE = re.compile(r"(truck|ट्रक|line|row|लाइन)\s*(no\.?|#)?\s*$", re.IGNORECASE)
CLAUSE_END = re.compile(r"[.;!?।\n](?=\s|$)|[.;!?।\n]")
RUPEE_UNITS = {"rs", "rs_per_qtl"}
UNIT_KIND = {"rs": "rs", "rs_per_qtl": "rs", "qtl": "qtl", "km": "km", "days": "days", "count": "count",
             "pct": "pct", "rs_per_km": "rs", "date": "date", "text": "text"}


@dataclass
class Token:
    start: int
    end: int
    value: float
    tol: float
    rupee: bool
    unit: str            # rs, qtl, km, pct, days or ""


@dataclass
class Finding:
    start: int
    end: int
    kind: str            # ok, mismatch, unknown, bare, uncited, stray, entity
    fact: str | None = None
    message: str = ""
    value: object = None


@dataclass
class Report:
    findings: list = field(default_factory=list)

    def counts(self) -> dict:
        out: dict = {}
        for f in self.findings:
            out[f.kind] = out.get(f.kind, 0) + 1
        return out

    @property
    def clean(self) -> bool:
        return not any(f.kind in ("mismatch", "unknown", "stray", "entity") for f in self.findings)


def _tokens(text: str) -> list[Token]:
    t = text.translate(DEV)
    out = []
    for m in NUM.finditer(t):
        raw = m.group("num")
        digits = raw.replace(",", "")
        try:
            v = float(digits)
        except ValueError:
            continue
        dec = len(digits.split(".")[1]) if "." in digits else 0
        tol = 0.5 * 10 ** (-dec)
        scale = (m.group("scale") or "").strip().casefold()
        if scale:
            k = SCALE.get(scale, SCALE.get(scale.rstrip("."), 1))
            v, tol = v * k, tol * k
        unit_raw = (m.group("unit") or "").strip().casefold()
        if unit_raw.startswith(("km", "कि")):
            unit = "km"
        elif unit_raw.startswith("%"):
            unit = "pct"
        elif unit_raw.startswith(("day", "दिन", "दिवस")):
            unit = "days"
        elif unit_raw and m.group("cur") is None and unit_raw in ("qtl", "quintal", "quintals", "क्विंटल"):
            unit = "qtl"
        else:
            unit = ""
        rupee = bool(m.group("cur")) or "/" in unit_raw or "per" in unit_raw or "प्रति" in unit_raw
        start = m.start("cur") if m.group("cur") else m.start("num")
        if ABOUT.search(t[max(0, start - 14):start]):
            tol = max(tol, abs(v) * 0.01)
        out.append(Token(start, m.end(), v, tol, rupee, unit))
    return out


def _is_date_or_ordinal(text: str, tok: Token) -> bool:
    after = text[tok.end:tok.end + 12]
    before = text[max(0, tok.start - 12):tok.start]
    if DATEISH.search(after) or DATE_BEFORE.search(before) or ORDINAL_BEFORE.search(before):
        return True
    if 2020 <= tok.value <= 2030 and tok.value == int(tok.value) and not tok.rupee:
        return True
    if re.match(r"\s*[-–]\s*\d{1,2}\s*" + MONTHS, after, re.IGNORECASE):
        return True
    # a day in a list of days before a month: "7 and 8 Dec", "5, 6 and 7 Dec", "७ व ८ डिसेंबर", "7 और 8 दिसंबर"
    if tok.value == int(tok.value) and 1 <= tok.value <= 31 and not tok.rupee and not tok.unit:
        if DAY_LIST.match(text[tok.end:tok.end + 40]):
            return True
    return False


def _clause_start(text: str, pos: int, commas: bool) -> int:
    i = pos - 1
    stops = ".;!?।\n" + ("," if commas else "")
    while i >= 0:
        if text[i] in stops and (text[i] != "." or i + 1 >= len(text) or not text[i + 1].isdigit()):
            return i + 1
        i -= 1
    return 0


def fmt_value(f: dict) -> str:
    from .fmt import rs
    v, u = f.get("value"), f.get("unit")
    if u == "rs":
        return rs(v)
    if u == "rs_per_qtl":
        return rs(v) + "/qtl"
    if u in ("qtl", "km", "days"):
        return f"{v} {u}"
    return str(v)


def _matches(t: Token, f: dict) -> bool:
    fv = f.get("value")
    if not isinstance(fv, (int, float)):
        return False
    kind_f = UNIT_KIND.get(f.get("unit"), "")
    if t.rupee and kind_f != "rs":
        return False
    if t.unit and t.unit != kind_f:
        return False
    fv = float(fv)
    # a loss written in words ("₹2,16,918 behind") matches a negative fact; an explicit minus must agree
    return abs(t.value - fv) <= t.tol + 1e-9 or (fv < 0 and abs(t.value - abs(fv)) <= t.tol + 1e-9)


def _sentence_start(text: str, pos: int) -> int:
    i = pos - 1
    while i >= 0:
        ch = text[i]
        if ch in "\n।!?" or (ch == "." and (i + 1 >= len(text) or text[i + 1] in " \n")):
            return i + 1
        i -= 1
    return 0


def check(reply: str, facts: dict, user_numbers: set | None = None, names: dict | None = None) -> Report:
    """facts: {"A3": {"value":..., "unit":..., "label":..., "entity":...}}; names: {variant(lower): mandi}.

    Citations come singly ("₹2,306/qtl [A2]") or in clusters after a list of figures
    ("₹700 to ₹2,880, modal ₹2,300/qtl [A1][A2][A3]", what the real model writes). A cluster's
    scope runs from the previous cluster or the sentence start; every figure in it must equal
    one of the cluster's facts. A single citation must match its nearest figure.
    """
    user_numbers = user_numbers or set()
    names = names or {}
    text = unicodedata.normalize("NFC", reply)
    toks = [t for t in _tokens(text) if not _is_date_or_ordinal(text, t)]
    rep = Report()
    used: set = set()
    cites = list(CITE.finditer(text))
    clusters, cur = [], []
    for m in cites:
        if cur and re.fullmatch(r"[\s,]*", text[cur[-1].end():m.start()]):
            cur.append(m)
        else:
            if cur:
                clusters.append(cur)
            cur = [m]
    if cur:
        clusters.append(cur)
    prev_end = 0
    for cl in clusters:
        c0, c1 = cl[0].start(), cl[-1].end()
        scope0 = max(prev_end, _sentence_start(text, c0))
        prev_end = c1
        ids = [m.group(1) + m.group(2) for m in cl]
        known = {i: facts[i] for i in ids if i in facts}
        for m, i in zip(cl, ids):
            if i not in facts:
                rep.findings.append(Finding(m.start(), m.end(), "unknown", i, f"[{i}] is not a fact from this conversation"))
        in_scope = [t for t in toks if t.start >= scope0 and t.end <= c0 and id(t) not in used]
        if len(cl) == 1 and known:
            i = ids[0]
            f = known[i]
            clause = [t for t in in_scope if t.start >= _clause_start(text, c0, commas=False)]
            near = [t for t in clause if c0 - t.end <= 40]
            # the cited figure may sit earlier in the clause than a threshold quoted from the fact's own label
            # ("on only 5 days beat home by more than Rs 10/qtl [A53]"); unmatched figures stay uncited or stray
            hit = next((t for t in reversed(clause) if _matches(t, f)), None)
            if hit is not None:
                used.add(id(hit))
                rep.findings.append(Finding(hit.start, c1, "ok", i, f.get("label", ""), f.get("value")))
            elif near:
                t = near[-1]
                used.add(id(t))
                fv = f.get("value")
                if isinstance(fv, (int, float)) and t.rupee and UNIT_KIND.get(f.get("unit"), "") != "rs":
                    msg = f"[{i}] is {f.get('label')} ({fmt_value(f)}), not a rupee amount"
                else:
                    msg = f"does not match [{i}] = {fmt_value(f)}"
                rep.findings.append(Finding(t.start, c1, "mismatch", i, msg))
            else:
                rep.findings.append(Finding(cl[0].start(), c1, "bare", i, fmt_value(f), f.get("value")))
        elif known:
            matched_any = False
            for t in in_scope:
                fid = next((i for i in ids if i in known and _matches(t, known[i])), None)
                if fid:
                    used.add(id(t))
                    matched_any = True
                    rep.findings.append(Finding(t.start, t.end, "ok", fid, known[fid].get("label", ""), known[fid].get("value")))
            rep.findings.append(Finding(c0, c1, "cluster", ",".join(ids), "" if matched_any else "no figure before these citations"))
        # entity check: a cited fact about one mandi, in a clause that names only other mandis
        if names:
            seg_start = _clause_start(text, c0, commas=True) if len(cl) == 1 else scope0
            seg = text[seg_start:c0].casefold()
            named = {mandi for variant, mandi in names.items() if _mentions(seg, variant)}
            for i, f in known.items():
                ent = f.get("entity")
                about = set(ent) if isinstance(ent, (list, tuple)) else {ent} if ent and ent != "plan" else set()
                if about and named and not (about & named):
                    rep.findings.append(Finding(c0, c1, "entity", i,
                                                f"cited fact is about {' and '.join(sorted(about))}, but this clause "
                                                f"names {', '.join(sorted(named))}"))
    for t in toks:
        if id(t) in used:
            continue
        if any(abs(t.value - u) <= t.tol + 1e-9 for u in user_numbers):
            continue
        if any(_matches(t, f) for f in facts.values()):
            rep.findings.append(Finding(t.start, t.end, "uncited", None, "equals a fact but is not cited"))
        else:
            rep.findings.append(Finding(t.start, t.end, "stray", None, "not from the data"))
    rep.findings.sort(key=lambda f: (f.start, f.end))
    return rep


def _mentions(seg: str, variant: str) -> bool:
    if not variant:
        return False
    if variant.isascii():
        return re.search(rf"(?<![\w]){re.escape(variant)}(?![\w])", seg) is not None
    return variant in seg


def user_numbers(text: str) -> set:
    return {t.value for t in _tokens(text)}
