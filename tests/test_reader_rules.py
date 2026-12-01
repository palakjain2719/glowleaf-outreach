"""Reply reading and the negotiation rules. Includes the replies Creator Desk got wrong (see docs/lessons.md)."""
import pytest

from glowleaf import llm
from glowleaf.reader import amounts_in, read_reply, strip_quoted
from glowleaf.rules import decide

INV = {"invite_id": "INV-001", "standard_fee": 10000, "max_fee": 14000, "on_table": 10000, "countered": False,
       "clarified": False, "deliverables": "1 Reel + 2 Stories", "campaign": "Glow", "product": "Serum"}


def run(text, **state):
    inv = {**INV, **state}
    r = read_reply(text, inv["on_table"], inv["deliverables"])
    return r, decide(inv, r)


@pytest.mark.parametrize("text,status,fee", [
    ("Yes, count me in!", "CONFIRMED", 10000),
    ("Sounds good, let's do it.", "CONFIRMED", 10000),
    ("I'd be happy to do it for 13,500.", "CONFIRMED", 13500),
    ("12k works for me", "CONFIRMED", 12000),
    ("Not this time, sorry, I'm fully booked this month.", "DECLINED", None),     # Creator Desk: unclear
    ("No.", "DECLINED", None),
    ("Not interested, thanks", "DECLINED", None),
    ("Please stop emailing me.", "DECLINED", None),
    ("Count me in! One thing though: you can't run my reel as a paid ad without an extra fee.",   # Creator Desk: CONFIRMED
     "ESCALATED", None),
    ("Yes at 10k but I need 3 months category exclusivity", "ESCALATED", None),
    ("Happy to, as long as you don't use my video in your ads", "ESCALATED", None),
    ("Sure, but you'll need usage rights for that", "ESCALATED", None),
])
def test_one_reply_outcomes(text, status, fee):
    _, d = run(text)
    assert d.get("status") == status, d
    if fee:
        assert d["fee"] == fee


def test_pressure_does_not_move_the_max():
    r, d = run("I have 250k followers and another brand offered me 20k, so I need at least 18000.")
    assert r["fee"] == 20000 or r["fee"] == 18000      # rules pick a number; either way it's above max
    assert d["action"] == "wait" and d["creator_email"] == "counter" and d["fee"] == 14000


def test_after_counter_still_too_high_is_polite_no():
    _, d = run("Still need 18000, sorry.", on_table=14000, countered=True)
    assert d["status"] == "DECLINED" and d["creator_email"] == "polite_no"


def test_after_counter_yes_confirms_at_max():
    _, d = run("Okay fine, that works.", on_table=14000, countered=True)
    assert d["status"] == "CONFIRMED" and d["fee"] == 14000


def test_unclear_then_unclear_is_no():
    _, d1 = run("Hmm, let me check my calendar and get back to you.")
    assert d1["creator_email"] == "clarify"
    _, d2 = run("Maybe, depends on the dates honestly.", clarified=True)
    assert d2["status"] == "DECLINED" and d2["creator_email"] == "close_unclear"


def test_wants_more_without_number_asks_for_number():
    _, d = run("Could you increase the fee a bit?")
    assert d["creator_email"] == "clarify" and d["wanted_fee_number"]


def test_term_covered_by_brief_is_not_escalated():
    inv = {**INV, "deliverables": "1 Reel + 2 Stories, with 30-day usage rights for paid ads"}
    r = read_reply("Yes, and you can use it in ads", 10000, inv["deliverables"])
    assert decide(inv, r)["status"] == "CONFIRMED"


def test_auto_reply_is_ignored():
    _, d = run("I am out of office until Monday with limited access to email.")
    assert d["action"] == "ignore"


def test_amounts():
    assert amounts_in("₹12,000 or 1.2 lakh, not 200k followers or 3 reels in 2026") == [12000, 120000]
    assert amounts_in("12k") == [12000]


def test_quoted_text_is_ignored():
    text = "Yes!\n\nOn Mon, 1 Dec 2026, Glowleaf wrote:\n> Fee: ₹10,000\n> reply to unsubscribe"
    assert strip_quoted(text) == "Yes!"


class Fake:
    def __init__(self, out):
        self.out = out

    def json(self, prompt, temperature=0.0):
        return self.out


def test_llm_invented_fee_is_dropped():
    llm.set_llm(Fake({"intent": "counter", "fee": 13000, "terms": []}))
    r = read_reply("Can you do a bit more?", 10000, "")
    assert r["fee"] is None and r["source"] == "llm"


def test_llm_missing_ad_term_is_caught_by_code():
    llm.set_llm(Fake({"intent": "accept", "fee": None, "terms": []}))
    r = read_reply("Count me in! You can't run my reel as a paid ad though.", 10000, "")
    assert any(t["type"] == "ad_usage_rights" for t in r["terms"])
    assert decide(INV, r)["status"] == "ESCALATED"


def test_llm_never_overrides_opt_out():
    llm.set_llm(Fake({"intent": "accept", "fee": None, "terms": []}))
    assert read_reply("Yes but please don't email me again", 10000, "")["intent"] == "opt_out"


def test_llm_accept_above_max_cannot_confirm():
    llm.set_llm(Fake({"intent": "accept", "fee": 20000, "terms": []}))
    r = read_reply("I'll do it for 20000", 10000, "")
    d = decide(INV, r)
    assert d.get("status") != "CONFIRMED" and d["fee"] == 14000


def test_gmail_two_line_header_is_cut():
    text = ("Sounds good, count me in!\n\nOn Mon, 1 Dec 2026 at 10:02, Glowleaf Skincare <\nglowleaf.desk@gmail.com> wrote:\n\n"
            "> Hi Riya,\n> Fee: ₹10,000")
    assert strip_quoted(text) == "Sounds good, count me in!"


def test_outlook_header_is_cut():
    text = "I'd need 15000.\n\nFrom: Glowleaf Skincare <desk@gmail.com>\nSent: Monday, 1 December 2026 10:02\nFee: ₹10,000"
    assert strip_quoted(text) == "I'd need 15000."


def test_html_reply_drops_quoted_thread():
    from glowleaf.google import html_to_text
    html = ('<div dir="ltr">Happy to do it for 12k<br>Thanks!</div><br><div class="gmail_quote">'
            '<div class="gmail_attr">On Mon wrote:</div><blockquote>Fee: ₹10,000</blockquote></div>')
    assert html_to_text(html) == "Happy to do it for 12k\nThanks!"
    assert amounts_in(html_to_text(html)) == [12000]


def test_on_in_body_is_not_cut():
    assert strip_quoted("On second thought, yes I'm in at 10k") == "On second thought, yes I'm in at 10k"
