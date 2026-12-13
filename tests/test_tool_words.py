"""A refusal is an answer too. Found by live drills of brief B27 ("change one detail", 13 Dec): every changed
detail that landed on a refusal got red marks on a correct reply, because a refusal had no facts. The model cited
it anyway ([B1], [B]) and repeated its figures ("the 7 days to 11 Nov"). Now the reason is a fact in the tool's own
words, and so is each note on the data. A figure cited to those words must appear in them."""
import pytest

from mandi_desk import numbers, tools
from mandi_desk.rule import check_trip_quote, plan_trucks

Q1 = "What did red onion fetch at Lasalgaon on 10 Dec 2026?"
Q2 = ("I have 160 quintals of red onion at Lasalgaon and our trucks carry 70 quintals. At most one truck per mandi, "
      "within 150 km. Where should each truck go, and how much more do we make than selling everything at Lasalgaon?")
QT = ("A transporter quotes ₹1,400 for the whole trip to take 20 quintals of red onion from Vinchur to Lasalgaon. "
      "Over 5 to 11 Dec 2026, on how many days would that trip have beaten selling at Vinchur?")
PLAN = {"commodity": "Onion", "origin": "Lasalgaon", "quantity_qtl": 160, "variety": "Red", "truck_capacity_qtl": 70,
        "max_km": 150, "max_trucks_per_mandi": 1}
QUOTE = {"commodity": "Onion", "origin": "Vinchur", "destination": "Lasalgaon", "quantity_qtl": 20, "trip_cost_rs": 1400,
         "variety": "Red", "date_from": "2026-12-05", "date_to": "2026-12-11"}
TOOLS = {"get_prices": tools.get_prices, "plan_trucks": plan_trucks, "check_trip_quote": check_trip_quote,
         "dataset_info": lambda s, a: tools.dataset_info(s, a)}

# The four replies, word for word, that DeepSeek V4.1 Flash wrote in the 13 Dec drills, with the calls behind them.
DRILLS = {
    "a month changed: Q1 on 10 Nov": (
        [Q1, "And on 10 November 2026?"],
        [("get_prices", {"commodity": "Onion", "market": "Lasalgaon", "date": "2026-12-10", "variety": "Red"}),
         ("get_prices", {"commodity": "Onion", "date": "2026-11-10", "market": "Lasalgaon", "variety": "Red"})],
        "There's no red onion price for Lasalgaon on 10 Nov 2026 — the yard didn't report that day; its last report "
        "before was 4 Nov and the next after was 13 Nov [B1]. Mandis that did report onion on 10 Nov include Vinchur, "
        "Lasur Station, Rahuri, Chattrapati Sambhajinagar and Ahilyanagar (Omchatinya, private) [B1]. I can pull any "
        "of those for that date if useful."),
    # "a category changed: Q2 for tomato" was a refusal too; with decision D8 it is a plan without a home row
    # (tests/test_plan_without_home.py), so its drill reply, written for a refusal, no longer applies.
    "a month changed: Q2 as of 11 Nov": (
        [Q2, "Same, but planning as of 11 November 2026."],
        [("plan_trucks", PLAN), ("plan_trucks", {**PLAN, "as_of": "2026-11-11"}),
         ("get_prices", {"commodity": "Onion", "market": "Lasalgaon", "date_from": "2026-11-01", "date_to": "2026-11-30"})],
        "That plan can't be computed: Lasalgaon reported no Red onion price in the 7 days to 11 Nov 2026, so there is "
        "no home price to compare against — its last Red quote before that was ₹4,500/qtl on 4 Nov [C5], and the next "
        "is ₹4,700/qtl on 13 Nov [C7]. Mandis in reach that did report in that window are Pimpalgaon Baswant, "
        "Sangamner, Deola (Shri Rameshwar, private), Devala and Umrane. Ask me again with as_of 18 Nov 2026 (a window "
        "with five Lasalgaon Red days, 13–18 Nov), or ask for a comparison of those mandis over 5–11 Nov instead."),
    "a month changed: the quote over 5 to 11 Nov": (
        [QT, "Same quote, but over 5 to 11 Nov 2026."],
        [("check_trip_quote", QUOTE), ("check_trip_quote", {**QUOTE, "date_from": "2026-11-05", "date_to": "2026-11-11"}),
         ("dataset_info", {})],
        "That window can't be tested: between 5 and 11 Nov 2026 there was no day on which both Vinchur and Lasalgaon "
        "reported Red onion [B]. Lasalgaon's last report before the gap was 4 Nov and its next was 13 Nov, while "
        "Vinchur reported Red on only 2 days of that week [B]. The dataset notes that only 0 to 3 Nashik mandis "
        "reported each day from 6 to 12 Nov (Diwali), so this is missing data, not a closure [C]. Try a window such as "
        "1 to 15 Nov 2026, or 1 to 11 Nov, which includes Lasalgaon's 4 Nov report."),
}


def conversation(real, texts, calls):
    facts, user = {}, set()
    for t in texts:
        user |= numbers.user_numbers(t)
    envs = []
    for n, (tool, args) in enumerate(calls):
        e = TOOLS[tool](real, {k: v for k, v in args.items() if v is not None})
        envs.append(e)
        user |= numbers.arg_numbers(args)                    # as the chat service does
        for f in e["facts"]:
            facts["ABC"[n] + f["id"]] = f
    return facts, user, envs


@pytest.mark.parametrize("name", list(DRILLS))
def test_the_drill_replies_on_a_refusal_now_pass_the_check(real, name):
    texts, calls, reply = DRILLS[name]
    facts, user, envs = conversation(real, texts, calls)
    assert envs[1]["answer"] is None                     # every one of these changed details is a refusal
    rep = numbers.check(reply, facts, user, tools.name_map(real))
    assert rep.clean, [(f.kind, reply[f.start:f.end], f.message) for f in rep.findings if f.kind in numbers.FLAGS]
    kinds = {reply[f.start:f.end]: f.kind for f in rep.findings}
    if "Q1 on 10 Nov" in name:
        assert [f.kind for f in rep.findings] == ["source", "source"]       # cited, never filled in with a value
    if "as of 11 Nov" in name:
        assert kinds["7 days"] == "uncited"                                  # stated in the reason, not stray
    if "quote" in name:
        assert kinds["2 days"] == "ok" and kinds["0"] == "ok" and kinds["3"] == "ok"   # [B] and [C] cite whole calls


def test_every_refusal_carries_its_reason_as_its_last_fact(real):
    for e in (tools.get_prices(real, {"commodity": "Tomato", "market": "Lasalgaon"}),
              plan_trucks(real, {**PLAN, "as_of": "2026-11-11"}),
              check_trip_quote(real, {**QUOTE, "date_from": "2026-11-05", "date_to": "2026-11-11"}),
              tools.compare_prices(real, {"commodity": "Onion", "date_from": "2026-12-11", "date_to": "2026-12-01"})):
        assert e["answer"] is None
        f = e["facts"][-1]
        assert (f["unit"], f["value"]) == ("text", e["reason"]) and f["id"] == str(len(e["facts"]))


def test_a_figure_cited_to_a_refusal_must_be_in_its_words(real):
    facts, user, _ = conversation(real, *DRILLS["a month changed: Q2 as of 11 Nov"][:2])
    good = numbers.check("Lasalgaon reported no Red onion price in the 7 days to 11 Nov 2026 [B1].", facts, user)
    assert [f.kind for f in good.findings] == ["ok"]
    bad = numbers.check("Lasalgaon reported no Red onion price in the 8 days to 11 Nov 2026 [B1].", facts, user)
    assert [f.kind for f in bad.findings] == ["mismatch"] and "do not state 8 days" in bad.findings[0].message


def test_a_note_does_not_excuse_an_unrelated_small_number(real):
    """The Diwali note says "0 to 3 Nashik mandis". Quoted with its own words, uncited, it is grey; "3 trucks" is not
    in any tool's words and stays red."""
    facts, user, _ = conversation(real, ["What is in this data?"], [("dataset_info", {})])
    ok = numbers.check("Only 0 to 3 Nashik mandis reported each day of Diwali.", facts, user)
    assert {f.kind for f in ok.findings} == {"uncited"}
    bad = numbers.check("Send 3 trucks.", facts, user)
    assert [f.kind for f in bad.findings] == ["stray"]


def test_a_whole_call_citation_needs_the_call(real):
    facts, user, _ = conversation(real, [Q2], [("plan_trucks", PLAN)])
    rep = numbers.check("The plan is worth ₹3,50,964 [A]. Ask again [Z].", facts, user, tools.name_map(real))
    assert [f.kind for f in rep.findings] == ["ok", "cluster", "unknown"]


def test_the_mandi_list_and_the_refusal_list_have_one_order(real):
    """DuckDB returns GROUP BY groups in a different order in each process. The refusal for Q2 as of 11 Nov named
    three different sets of yards in three runs of the same code (13 Dec). Mandis are now sorted by name, and the
    yards a refusal names come most reports first and, at equal reports, nearest first."""
    assert list(real.mandis) == sorted(real.mandis)
    reason = plan_trucks(real, {**PLAN, "as_of": "2026-11-11"})["reason"]
    listed = reason.split("the most reports: ")[1].split(";")[0].split(", ")
    got = [(m.rsplit(" ", 4)[0], int(m.rsplit(" ", 4)[1])) for m in listed]
    assert got[0] == ("Lasalgaon(Vinchur)", 2)
    key = [(-n, real.km[("Lasalgaon", m)]) for m, n in got]
    assert key == sorted(key)


def test_the_eval_runs_on_the_11_nov_plan_now_pass(real):
    """Run 20261213-123903, question q2-nov-gap: the model widened the window to 30 days itself and said so. Three
    replies were flagged for figures that were right: "7-day" (a hyphen hid the unit), "the 30 days" (the model's own
    argument) and "the remaining 90 qtl" (70 + 20 at home, added up by the model). Now the tokenizer reads "7-day", a
    call's arguments count like the user's numbers, and the plan states what several loads to one mandi add up to."""
    texts = ["I have 160 quintals of red onion at Lasalgaon and our trucks carry 70 quintals. At most one truck per "
             "mandi, within 150 km. Planning as of 11 November 2026, where should each truck go, and how much more do "
             "we make than selling everything at Lasalgaon?"]
    calls = [("plan_trucks", {**PLAN, "as_of": "2026-11-11"}),
             ("plan_trucks", {**PLAN, "as_of": "2026-11-11", "days": 30})]
    facts, user, envs = conversation(real, texts, calls)
    home = [f for f in envs[1]["facts"] if f["label"].startswith("Quintals sold at Lasalgaon (home), all")]
    assert [f["value"] for f in home] == [90]
    reply = ("A 7-day window gave no answer because Lasalgaon published no Red onion price in the 7 days to 11 Nov 2026 "
             "(the Diwali gap) [A1], so I planned over the 30 days to 11 Nov 2026 instead. One truck of 70 qtl goes to "
             "Nandgaon and the remaining 90 qtl are sold at Lasalgaon.")
    rep = numbers.check(reply, facts, user, tools.name_map(real))
    assert rep.clean, [(f.kind, reply[f.start:f.end]) for f in rep.findings if f.kind in numbers.FLAGS]


def test_a_cited_figure_may_drop_the_unit_the_tool_wrote(real):
    """Eval run 20261213-123903, quote-nov-gap: "Vinchur itself reported red onion on only 2 of those days [A1]"
    against a reason that says "Red on 2 days" was flagged; where only one side writes the unit, they agree."""
    facts, user, _ = conversation(real, [QT], [("check_trip_quote", {**QUOTE, "date_from": "2026-11-05",
                                                                     "date_to": "2026-11-11"})])
    rep = numbers.check("Vinchur itself reported red onion on only 2 of those days [A1].", facts, user)
    assert [f.kind for f in rep.findings] == ["ok"]
    wrong = numbers.check("Vinchur itself reported red onion on only 2 km of road [A1].", facts, user)
    assert [f.kind for f in wrong.findings] == ["mismatch"]


def test_a_hyphen_does_not_hide_a_unit():
    toks = numbers._tokens("a 7-day window, 70-qtl trucks, a 150-km limit")
    assert [(t.value, t.unit) for t in toks] == [(7, "days"), (70, "qtl"), (150, "km")]
    assert numbers.arg_numbers({"days": 30, "as_of": "2026-11-11", "strict_variety": True}) == {30.0}


def test_a_zero_said_in_words_takes_its_window_from_the_label():
    """A zero fact whose label carries a window (decision D8 states one when home has no price). "No price in the
    7 days to 11 Nov [A1]" quotes the label; "on 7 days [A1]", with no "no", claims 7 and is a mismatch."""
    facts = {"A1": {"id": "1", "label": "Days in the 7 days to 11 Nov 2026 that Lasalgaon reported Red Onion",
                    "value": 0, "unit": "days"}}
    ok = numbers.check("Lasalgaon reported no Red onion price in the 7 days to 11 Nov 2026 [A1].", facts)
    assert sorted(f.kind for f in ok.findings) == ["source", "uncited"]
    bad = numbers.check("Lasalgaon reported Red onion on 7 days [A1].", facts)
    assert [f.kind for f in bad.findings] == ["mismatch"]


def test_the_managers_own_figure_beside_a_citation_of_the_tools_words(real):
    """Live run of 13 Dec, 15:28 (quote-nov-gap #0): a correct refusal got a red mark because ₹1,400, the quote the
    manager gave, stood near a citation of the refusal. A figure of the manager's own is not a claim about the data."""
    q = {**QUOTE, "date_from": "2026-11-05", "date_to": "2026-11-11"}
    facts, user, _ = conversation(real, [QT.replace("5 to 11 Dec", "5 to 11 Nov")], [("check_trip_quote", q)])
    reply = ("The quote can't be tested for 5–11 Nov 2026: Lasalgaon reported no onion at all in that window (its last "
             "report was 4 Nov and next 13 Nov), so there is no day when both yards had a Red Onion price [A1]. Since "
             "the two markets never reported on the same day, I can't say how many days the ₹1,400 trip would have "
             "won [A1]. You could ask about a window that includes 13 Nov, when Lasalgaon reports again.")
    assert numbers.check(reply, facts, user).clean
    wrong = reply.replace("the ₹1,400 trip", "the ₹1,450 trip")          # not the manager's figure: still red
    assert [f.kind for f in numbers.check(wrong, facts, user).findings if f.kind in numbers.FLAGS] == ["mismatch"]


def test_nashik_as_hindi_writes_it(real):
    """Live run of 13 Dec, 15:28 (q2-hi #0): the reply sent loads to नासिक, सिन्नर and लासलगाव and cited one fact for
    each. नासिक, the Hindi spelling, was not a known name for Nashik, so the Nashik fact looked misplaced."""
    names = tools.name_map(real)
    assert names["नासिक"] == "Nashik" and names["नाशिक"] == "Nashik"
    facts, user, _ = conversation(real, ["160 क्विंटल, 70 क्विंटल के ट्रक, 150 किमी"], [("plan_trucks", PLAN)])
    reply = "कल 70 क्विंटल नासिक, 70 क्विंटल सिन्नर और 20 क्विंटल लासलगाव में बेचें [A10][A19][A28]।"
    rep = numbers.check(reply, facts, user, names)
    assert rep.clean, [(f.kind, f.message) for f in rep.findings if f.kind in numbers.FLAGS]
    swapped = numbers.check("नासिक में ₹2,250/qtl का भाव है [A21]।", facts, user, names)      # A21 is Sinner's price
    assert [f.kind for f in swapped.findings if f.kind in numbers.FLAGS] == ["entity"]


def test_a_thousands_comma_does_not_hide_the_mandi(real):
    """Found 13 Dec by the negative case of the test above. A clause was taken to start at the last comma, and the
    comma inside "₹2,250" counted, so the mandi check read only "250/qtl" and never saw the mandi named before the
    figure. Nearly every price here has that comma: a price cited under the wrong mandi showed green."""
    facts, user, _ = conversation(real, [Q2], [("plan_trucks", PLAN)])
    names = tools.name_map(real)
    assert (facts["A12"]["entity"], facts["A12"]["value"]) == ("Nashik", 2300)
    assert (facts["A21"]["entity"], facts["A21"]["value"]) == ("Sinner", 2250)

    def flags(text):
        return [f.kind for f in numbers.check(text, facts, user, names).findings if f.kind in numbers.FLAGS]

    assert flags("Sinner paid ₹2,250/qtl [A21].") == []
    assert flags("Nashik paid ₹2,250/qtl [A21].") == ["entity"]              # Sinner's price under Nashik's name
    assert flags("Nashik paid ₹2250/qtl [A21].") == ["entity"]               # the same without the comma
    assert flags("Truck 1 goes to Nashik at ₹2,300/qtl [A12] and truck 2 to Sinner at ₹2,250/qtl [A21].") == []
    assert flags("Truck 1 goes to Sinner at ₹2,300/qtl [A12], and truck 2 to Nashik at ₹2,250/qtl [A21].") \
        == ["entity", "entity"]                                              # the two swapped
    assert flags("The road to Nashik is 56.8 km [A11].") == []               # a decimal point is not a clause end
