"""SPEC §8 and §18.3: the number check on what the model actually writes."""
from mandi_desk.numbers import check, user_numbers

F = {"A2": {"value": 2306, "unit": "rs_per_qtl", "label": "net per quintal at Pimpalgaon Baswant", "entity": "Pimpalgaon Baswant"},
     "A5": {"value": 61, "unit": "count", "label": "rows used"},
     "A7": {"value": 188100, "unit": "rs", "label": "load value", "entity": "A"},
     "A9": {"value": 350964, "unit": "rs", "label": "plan total", "entity": "plan"},
     "A3": {"value": 70, "unit": "qtl", "label": "Truck 1: 70 qtl to Nashik", "entity": "Nashik"},
     "A4": {"value": 4.8, "unit": "rs_per_qtl", "label": "E ahead by", "entity": "E"}}
NAMES = {"nashik": "Nashik", "नाशिक": "Nashik", "sinner": "Sinner", "sinnar": "Sinner", "pimpalgaon": "Pimpalgaon Baswant",
         "pimpalgaon baswant": "Pimpalgaon Baswant"}

def kinds(text, **kw):
    return [(f.kind, f.fact) for f in check(text, F, names=NAMES, **kw).findings]

def test_number_and_citation_verify():
    assert kinds("Pimpalgaon pays ₹2,306/qtl [A2].") == [("ok", "A2")]

def test_mismatch_flagged():
    r = check("Pimpalgaon pays ₹2,300 [A2].", F, names=NAMES)
    assert [(f.kind, f.message) for f in r.findings] == [("mismatch", "does not match [A2] = ₹2,306/qtl")]

def test_bare_citation_renders_value():
    r = check("The net is [A2].", F)
    assert r.findings[0].kind == "bare" and r.findings[0].message == "₹2,306/qtl"

def test_indian_grouping_and_lakh_precision():
    assert kinds("Load value ₹1,88,100 [A7].") == [("ok", "A7")]
    assert kinds("The plan earns ₹3.51 lakh [A9].") == [("ok", "A9")]
    assert kinds("The plan earns ₹3.6 lakh [A9].") == [("mismatch", "A9")]
    assert kinds("The plan earns about ₹3,52,000 [A9].") == [("ok", "A9")]

def test_row_count_cannot_validate_a_price():
    assert kinds("It costs ₹61 [A5].") == [("mismatch", "A5")]

def test_devanagari_digits_and_hindi():
    assert kinds("पिंपलगांव में ₹२,३०६ प्रति क्विंटल [A2] मिलेगा।") == [("ok", "A2")]

def test_stray_and_uncited_and_user_numbers():
    k = kinds("Send 160 qtl; Nashik gets ₹2,306/qtl and maybe ₹2,999.", user_numbers=user_numbers("I have 160 quintals"))
    assert k == [("uncited", None), ("stray", None)]

def test_dates_and_ordinals_ignored():
    assert kinds("On 11 Dec 2026, Truck 2 goes; prices up to Dec 11.") == []

def test_decimal_precision():
    assert kinds("E is ahead by ₹4.8/qtl [A4], a close call.") == [("ok", "A4")]

def test_entity_check():
    assert kinds("Sinner gets 70 qtl [A3].") == [("ok", "A3"), ("entity", "A3")]
    assert kinds("Nashik gets 70 qtl [A3], Sinner gets 70 qtl.")[:1] == [("ok", "A3")]
    assert ("entity", "A3") not in kinds("नाशिक को 70 क्विंटल [A3] भेजें।")

def test_unknown_id():
    assert set(kinds("₹2,306 [B9]")) == {("unknown", "B9"), ("uncited", None)}


G = {"A1": {"value": 2300, "unit": "rs_per_qtl", "label": "modal", "entity": "Lasalgaon"},
     "A2": {"value": 700, "unit": "rs_per_qtl", "label": "min", "entity": "Lasalgaon"},
     "A3": {"value": 2880, "unit": "rs_per_qtl", "label": "max", "entity": "Lasalgaon"},
     "A10": {"value": 70, "unit": "qtl", "label": "Truck 1: 70 qtl to Nashik", "entity": "Nashik"},
     "A19": {"value": 70, "unit": "qtl", "label": "Truck 2: 70 qtl to Sinner", "entity": "Sinner"},
     "A28": {"value": 20, "unit": "qtl", "label": "Truck 3: 20 qtl at Lasalgaon", "entity": "Lasalgaon"},
     "A54": {"value": -216918, "unit": "rs", "label": "full plan replay total gain", "entity": None}}
NAMES2 = {**NAMES, "lasalgaon": "Lasalgaon", "लासलगाव": "Lasalgaon", "सिन्नर": "Sinner"}

def test_cluster_after_a_list_of_figures():
    r = check("At Lasalgaon on 10 Dec 2026, red onion traded between ₹700 and ₹2,880 per quintal, with a modal price of ₹2,300/qtl [A1][A2][A3].", G, names=NAMES2)
    assert [f.kind for f in r.findings if f.kind != "cluster"] == ["ok", "ok", "ok"] and r.clean

def test_cluster_with_repeated_quantities_in_hindi():
    r = check("दो ट्रक बाहर भेजें: 70 क्विंटल नाशिक (Nashik) और 70 क्विंटल सिन्नर (Sinner), बाकी 20 क्विंटल लासलगाव में ही बेचें [A10][A19][A28]।", G, names=NAMES2)
    assert r.clean, [(f.kind, f.message) for f in r.findings]

def test_loss_in_words_matches_negative_fact():
    r = check("कुल मिलाकर ₹2,16,918 पीछे रहा [A54]।", G, names=NAMES2)
    assert [f.kind for f in r.findings] == ["ok"]

def test_cluster_figure_that_is_not_cited_fact_is_flagged():
    r = check("Prices ranged ₹700 to ₹2,999 [A2][A3].", G)
    assert ("stray" in [f.kind for f in r.findings]) and not r.clean


def test_cited_figure_earlier_in_clause_than_a_quoted_threshold():
    facts = {"A53": {"value": 5, "unit": "days", "label": "days it beat home by more than ₹10/qtl", "entity": "plan"},
             "A60": {"value": 10, "unit": "rs_per_qtl", "label": "close-call line", "entity": None}}
    r = check("ही संपूर्ण योजना फक्त ५ दिवसांत घरच्या विक्रीपेक्षा ₹10/qtl पेक्षा जास्त पुढे राहिली [A53].", facts)
    kinds = sorted(f.kind for f in r.findings)
    assert kinds == ["ok", "uncited"] and r.clean

def test_pair_fact_may_name_either_yard():
    facts = {"A13": {"value": 2, "unit": "days", "label": "days the trip beat selling at Lasalgaon(Vinchur)",
                     "entity": ["Lasalgaon(Vinchur)", "Lasalgaon"]}}
    names = {"vinchur": "Lasalgaon(Vinchur)", "lasalgaon": "Lasalgaon", "nashik": "Nashik"}
    assert check("That quote would have beaten selling at Vinchur on only 2 days [A13].", facts, names=names).clean
    bad = check("At Nashik it won on 2 days [A13].", facts, names=names)
    assert [f.kind for f in bad.findings if f.kind == "entity"] == ["entity"]


def test_days_listed_before_a_month_are_dates():
    facts = {"A8": {"value": 3000, "unit": "rs", "label": "room on 7 Dec", "entity": None}}
    for reply in ["The days it won were 7 and 8 Dec, when the room was ₹3,000 [A8].",
                  "It won on 5, 6 and 7 Dec; the best room was ₹3,000 [A8].",
                  "७ व ८ डिसेंबर रोजी जिंकली; सर्वात जास्त जागा ₹3,000 [A8].",
                  "7 और 8 दिसंबर को जीती; सबसे ज़्यादा गुंजाइश ₹3,000 [A8]।"]:
        r = check(reply, facts)
        assert r.clean and [f.kind for f in r.findings] == ["ok"], (reply, [(f.kind, f.message) for f in r.findings])


# Direction: the figures match, the words say the opposite. Facts from Q2 and the transporter's quote.
D = {"A12": {"value": -3.39, "unit": "rs_per_qtl", "label": "Track record (one full truck): mean gain over selling at home"},
     "A30": {"value": -216918, "unit": "rs", "label": "Track record (full plan): total gain over selling everything at home"},
     "A5": {"value": 16084, "unit": "rs", "label": "Gain over selling everything at home"},
     "A3": {"value": 6, "unit": "days", "label": "Track record (one full truck): went and beat home"},
     "A8": {"value": 3000, "unit": "rs", "label": "Room for freight on 7 Dec 2026"},
     "A11": {"value": -2000, "unit": "rs", "label": "Room for freight on 10 Dec 2026"},
     "A16": {"value": -4400, "unit": "rs", "label": "If the trip had run on every matched day: total over selling at home"},
     "A40": {"value": 2300, "unit": "rs_per_qtl", "label": "Nashik modal"},
     "A41": {"value": 700, "unit": "rs_per_qtl", "label": "Nashik min"}}

def dkinds(text):
    return [(f.kind, f.fact) for f in check(text, D).findings if f.kind not in ("cluster",)]

def test_a_loss_worded_as_a_gain_is_flagged():
    assert dkinds("On average it made ₹3.39 a quintal more than selling at home [A12].") == [("direction", "A12")]
    assert dkinds("The whole plan would have gained ₹2,16,918 [A30] over those days.") == [("direction", "A30")]
    assert dkinds("पूरी योजना से ₹2,16,918 का फ़ायदा होता [A30]।") == [("direction", "A30")]
    assert dkinds("संपूर्ण योजनेने ₹२,१६,९१८ जास्त मिळवले [A30].") == [("direction", "A30")]
    r = check("The mean gain over selling at home was ₹3.39/qtl [A12].", D)
    assert not r.clean and "a loss" in r.findings[0].message

def test_a_loss_worded_as_a_loss_passes():
    assert dkinds("On average it made ₹3.39 a quintal less than selling at home [A12].") == [("ok", "A12")]
    assert dkinds("The mean gain over selling at home was ₹3.39/qtl [A12], a loss.") == [("ok", "A12")]
    assert dkinds("और कुल मिलाकर ₹2,16,918 का नुकसान दिखा [A30]।") == [("ok", "A30")]
    assert dkinds("एकूण ₹२,१६,९१८ ची तूट आली [A30].") == [("ok", "A30")]
    assert dkinds("Run every day, it would have left you ₹4,400 worse off than selling at home [A16].") == [("ok", "A16")]

def test_another_figures_words_do_not_leak():
    # "beat" and "gains" belong to the figures before; the loss figure carries its own loss word
    assert dkinds("It beat home on 6 days [A3], but averaged ₹3.39 a quintal less [A12].") == [("ok", "A3"), ("ok", "A12")]
    assert dkinds("The plan gains ₹16,084 [A5] while the replay lost ₹2,16,918 [A30].") == [("ok", "A5"), ("ok", "A30")]
    assert dkinds("Room was ₹3,000 on 7 Dec [A8] but negative on 10 Dec [A11].") == [("ok", "A8"), ("bare", "A11")]

def test_a_written_minus_must_agree_with_the_sign():
    assert dkinds("The mean gain was −₹3.39/qtl [A12].") == [("ok", "A12")]
    assert dkinds("The whole plan: -₹2,16,918 [A30].") == [("ok", "A30")]
    assert dkinds("The plan gains −₹16,084 [A5].") == [("mismatch", "A5")]
    # a dash between two figures is a range, not a minus
    assert dkinds("Nashik traded ₹700–₹2,300 [A41][A40].") == [("ok", "A41"), ("ok", "A40")]
