"""The number check: every figure in a reply is matched to the data before the user sees it (SPEC §8, §18.3).

- A figure followed by a citation [A3] must equal fact A3, at the precision it was written
  ("₹3.51 lakh" means 3,51,000 ± 500; "about"/"लगभग" allows 1%). Units must agree:
  a rupee figure can never be validated by a count or a line number.
- A bare [A3] gets the fact's value inserted.
- Any other figure is neutral if it equals a fact value ("not cited"), ignored if it is the
  user's own number, a date or a truck ordinal, and red ("not from the data") otherwise.
- The entity check: a citation whose clause names a different mandi than the fact's own is red.
- A tool's own words are facts too (unit "text": a refusal's reason, a note on the data). A figure cited to one
  must appear in those words; a citation of one after a clause with no figure is a source and nothing is filled in.
  Known limit: a figure in the tool's words is matched by its value, currency and unit, not by what it counts.
- "[B]", a call cited as a whole, cites every fact of call B, like a cluster.
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field

DEV = str.maketrans("०१२३४५६७८९", "0123456789")
CITE = re.compile(r"\[([A-Z]{1,2})(\d{1,3})?\]")     # [A3] a fact; [A] the whole call
NUM = re.compile(
    r"(?P<cur>₹|Rs\.?\s?|INR\s?|रु\.?\s?|रुपये\s?)?"
    r"(?P<num>(?<![\w.])\d{1,3}(?:,\d{2,3})+(?:\.\d+)?|(?<![\w.,])\d+(?:\.\d+)?)"
    r"(?P<scale>\s?(?:lakh|lac|लाख|crore|cr|करोड़|करोड|k\b|thousand|हज़ार|हजार))?"
    r"(?P<unit>\s?-?\s?(?:/\s?(?:qtl|quintal|q)\b|per\s+(?:quintal|qtl)|प्रति\s?क्विंटल|/क्विंटल|qtl|quintals?|क्विंटल|km|किमी|कि\.मी\.|%|days?|दिन|दिवस))?",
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
    neg: bool = False    # written with a minus sign ("−₹2,000"); a range dash ("₹700–₹2,880") is not one


@dataclass
class Finding:
    start: int
    end: int
    kind: str            # ok, mismatch, unknown, bare, source, cluster, uncited, stray, entity, direction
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
        return not any(f.kind in FLAGS for f in self.findings)


FLAGS = ("mismatch", "unknown", "stray", "entity", "direction")
MINUS = "-−–"
# A zero said in words. With one, the figures in a cited zero fact's own label ("Days in the 7 days to 11 Nov that
# Lasalgaon reported Red Onion" = 0) are the label's, not its value: "no Red price in the 7 days to 11 Nov [A1]".
NEGATION = re.compile(r"\b(no|not|none|zero|nil|never|without)\b|n't|नहीं|नही|नाही|शून्य", re.IGNORECASE)
# Words that say which way a difference goes. A figure that equals a negative fact (a loss against selling at home)
# but is written without a minus is read by its own words: gain words and no loss word contradict the fact. Measured
# on the 186 replies recorded in eval runs: 86 such figures, all worded as losses, none flagged. Known limit: a
# sentence whose subject is home ("selling at home made Rs 3.39 more") is flagged, though it is right.
GAIN_WORDS = re.compile(r"\b(more|higher|above|(?<!change in )gain(s|ed)?|ahead|extra|profit(s|able)?|beat(s|ing)?|better|"
                        r"earn(s|ed)?|surplus)\b|ज़्यादा|ज्यादा|अधिक|फ़ायदा|फायदा|लाभ|बढ़त|मुनाफ़ा|मुनाफा|बेहतर|जास्त|नफा|चांगल",
                        re.IGNORECASE)
LOSS_WORDS = re.compile(r"\b(less|lower|below|behind|loss(es)?|lost|los(e|es|ing)|short(fall)?|wors(e|t)|minus|negative|"
                        r"deficit|under|down|cheaper|fell|drop(s|ped)?|cost(s|ing)?|trail(s|ed|ing)?|lag(s|ged)?)\b"
                        r"|कम|घाटा|घाटे|नुकसान|पीछे|हानि|नकारात्मक|माइनस|तोटा|तोट्या|तूट|मागे|घट|उणे|वजा", re.IGNORECASE)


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
        unit_raw = (m.group("unit") or "").strip().lstrip("-").strip().casefold()     # "7-day" reads as 7 days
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
        # a minus touching the figure, after a space or bracket: "−₹2,000", "(-3.39". After a digit it is a range.
        neg = start > 0 and t[start - 1] in MINUS and (start == 1 or not t[start - 2].isalnum())
        if neg:
            start -= 1
        if ABOUT.search(t[max(0, start - 14):start]):
            tol = max(tol, abs(v) * 0.01)
        out.append(Token(start, m.end(), v, tol, rupee, unit, neg))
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
        # a comma or a point between two digits is part of a figure ("₹2,250", "56.8 km"), not the end of a clause.
        # Until 13 Dec the comma counted, so the mandi check read only "250/qtl ..." and missed the mandi named
        # before the figure: "Nashik paid ₹2,250/qtl [Sinner's fact]" showed green.
        in_figure = 0 < i < len(text) - 1 and text[i - 1].isdigit() and text[i + 1].isdigit()
        if text[i] in stops and not (text[i] in ",." and in_figure) \
                and (text[i] != "." or i + 1 >= len(text) or not text[i + 1].isdigit()):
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


_WORDS: dict = {}


def _word_tokens(s: str) -> list:
    """The figures in a tool's own words, with the word after each; dates and ordinals left out."""
    got = _WORDS.get(s)
    if got is None:
        got = [(w, _next_word(s, w)) for w in _tokens(s) if not _is_date_or_ordinal(s, w)]
        if len(_WORDS) > 4096:
            _WORDS.clear()
        _WORDS[s] = got
    return got


def _next_word(text: str, t: Token) -> str:
    m = re.match(r"\s*([^\s\d.,;:!?()\[\]]+)", text[t.end:])
    return m.group(1).casefold() if m else ""


def _in_words(t: Token, f: dict, text: str | None = None) -> bool:
    """The figure appears in a text fact with the same value, currency and unit. With text (the reply), the figure
    is not cited: it must also carry a unit or be followed by the same word as in the tool's words, so "3 trucks"
    is not excused by a note's "0 to 3 Nashik mandis"."""
    if f.get("unit") != "text" or not isinstance(f.get("value"), str):
        return False
    for w, nxt in _word_tokens(f["value"]):
        if w.rupee != t.rupee or abs(w.value - t.value) > max(w.tol, t.tol) + 1e-9:
            continue
        if text is None:                 # cited: the units must agree where both are written ("2 of those days")
            if not (w.unit and t.unit and w.unit != t.unit):
                return True
        elif w.unit == t.unit and (t.unit or t.rupee or (nxt and _next_word(text, t) == nxt)):
            return True
    return False


def _matches(t: Token, f: dict) -> bool:
    if f.get("unit") == "text":
        return _in_words(t, f)
    fv = f.get("value")
    if not isinstance(fv, (int, float)):
        return False
    kind_f = UNIT_KIND.get(f.get("unit"), "")
    if t.rupee and kind_f != "rs":
        return False
    if t.unit and t.unit != kind_f:
        return False
    fv = float(fv)
    if t.neg:                       # an explicit minus must agree with the fact's sign
        return fv < 0 and abs(t.value - abs(fv)) <= t.tol + 1e-9
    # a loss written in words ("₹2,16,918 behind") matches a negative fact; _directions then reads those words
    return abs(t.value - fv) <= t.tol + 1e-9 or (fv < 0 and abs(t.value - abs(fv)) <= t.tol + 1e-9)


def _directions(text: str, rep: "Report", facts: dict) -> None:
    """A figure that equals a negative fact but carries no minus must not be worded as a gain. Its words run from the
    previous figure or citation to the next one, inside its sentence, so another figure's words do not leak in."""
    for n, f in enumerate(rep.findings):
        fa = facts.get(f.fact) if f.kind == "ok" else None
        v = fa.get("value") if fa else None
        if not isinstance(v, (int, float)) or v >= 0 or text[f.start] in MINUS:
            continue
        s0 = _sentence_start(text, f.start)
        m = re.compile(r"[!?।\n]|\.(\s|$)").search(text, f.start)
        left = max([s0] + [x.end for x in rep.findings if x.end <= f.start])
        right = min([m.start() if m else len(text)] + [x.start for x in rep.findings if x.start >= f.end])
        words = text[left:right]
        if GAIN_WORDS.search(words) and not LOSS_WORDS.search(words):
            rep.findings[n] = Finding(f.start, f.end, "direction", f.fact,
                                      f"[{f.fact}] is {fmt_value(fa)}, a loss, but the words here read as a gain", v)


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
    by_call: dict = {}
    for k in facts:
        m = re.fullmatch(r"([A-Z]{1,2})(\d+)", k)
        if m:
            by_call.setdefault(m.group(1), []).append(k)
    for v in by_call.values():
        v.sort(key=lambda k: int(re.sub(r"\D", "", k)))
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
        written = [m.group(1) + (m.group(2) or "") for m in cl]
        ids = []
        for m, i in zip(cl, written):
            if m.group(2) is None:            # [B]: the whole call
                if by_call.get(i):
                    ids += by_call[i]
                else:
                    rep.findings.append(Finding(m.start(), m.end(), "unknown", i, f"[{i}] is not a tool call with facts in this conversation"))
            elif i in facts:
                ids.append(i)
            else:
                rep.findings.append(Finding(m.start(), m.end(), "unknown", i, f"[{i}] is not a fact from this conversation"))
        known = {i: facts[i] for i in ids}
        in_scope = [t for t in toks if t.start >= scope0 and t.end <= c0 and id(t) not in used]
        if len(cl) == 1 and cl[0].group(2) is not None and known:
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
            elif (near and f.get("value") == 0 and NEGATION.search(text[_clause_start(text, c0, commas=False):c0])
                  and all(_in_words(t, {"unit": "text", "value": f.get("label") or ""}) for t in near)):
                for t in near:
                    used.add(id(t))
                    rep.findings.append(Finding(t.start, t.end, "uncited", None, f"from the label of [{i}]"))
                rep.findings.append(Finding(cl[0].start(), c1, "source", i, f"{f.get('label')}: 0"))
            elif near and f.get("unit") == "text" and all(
                    any(abs(t.value - u) <= t.tol + 1e-9 for u in user_numbers) for t in near):
                # "I can't say how many days the ₹1,400 trip would have won [B1]": the figure is the manager's own
                # (the quote, the lot), and the citation backs the sentence. Their figures are never data claims.
                rep.findings.append(Finding(cl[0].start(), c1, "source", i, f"{f.get('label')}: {f.get('value')}"))
            elif near:
                t = near[-1]
                used.add(id(t))
                fv = f.get("value")
                if f.get("unit") == "text":
                    msg = f"[{i}] is the tool's own words ({f.get('label')}), and they do not state {text[t.start:t.end].strip()}"
                elif isinstance(fv, (int, float)) and t.rupee and UNIT_KIND.get(f.get("unit"), "") != "rs":
                    msg = f"[{i}] is {f.get('label')} ({fmt_value(f)}), not a rupee amount"
                else:
                    msg = f"does not match [{i}] = {fmt_value(f)}"
                rep.findings.append(Finding(t.start, c1, "mismatch", i, msg))
            elif f.get("unit") == "text":     # a claim backed by the tool's own words: a source, never filled in
                rep.findings.append(Finding(cl[0].start(), c1, "source", i, f"{f.get('label')}: {f.get('value')}"))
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
            rep.findings.append(Finding(c0, c1, "cluster", ",".join(written), "" if matched_any else "no figure before these citations"))
        # entity check: a cited fact about one mandi, in a clause that names only other mandis
        if names:
            seg_start = _clause_start(text, c0, commas=True) if len(cl) == 1 else scope0
            seg = text[seg_start:c0].casefold()
            named = {mandi for variant, mandi in names.items() if _mentions(seg, variant)}
            for i, f in known.items():
                if i not in written:          # a call cited as a whole ([B]) names no one fact's mandi
                    continue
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
        if any(_matches(t, f) for f in facts.values() if f.get("unit") != "text"):
            rep.findings.append(Finding(t.start, t.end, "uncited", None, "equals a fact but is not cited"))
        elif any(_in_words(t, f, text) for f in facts.values()):
            rep.findings.append(Finding(t.start, t.end, "uncited", None, "stated in a tool's own words but not cited"))
        else:
            rep.findings.append(Finding(t.start, t.end, "stray", None, "not from the data"))
    rep.findings.sort(key=lambda f: (f.start, f.end))
    _directions(text, rep, facts)
    return rep


def _mentions(seg: str, variant: str) -> bool:
    if not variant:
        return False
    if variant.isascii():
        return re.search(rf"(?<![\w]){re.escape(variant)}(?![\w])", seg) is not None
    return variant in seg


def user_numbers(text: str) -> set:
    return {t.value for t in _tokens(text)}


def arg_numbers(args: dict) -> set:
    """The numbers a tool call was given (a window the model widened to 30 days, the user's 160 quintals). The
    receipt shows them as the call's inputs, so a reply may repeat them, as it may the user's own numbers."""
    return {float(v) for v in (args or {}).values() if isinstance(v, (int, float)) and not isinstance(v, bool)}
