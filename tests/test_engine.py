import re
"""End to end in sandbox mode: upload -> offers -> replies -> timers -> one summary."""
import datetime as dt

from glowleaf import config, engine
from glowleaf.samples import build_workbook, demo_invites

from .conftest import T0


def start(**kw):
    out = engine.upload(build_workbook(**kw), "demo.xlsx", mode="sandbox", now=T0)
    return out


def reply(cid, iid, text, minutes):
    return engine.tick(cid, now=T0 + dt.timedelta(minutes=minutes), injected={iid: text})


def test_full_campaign(sent):
    c = start()
    assert c["ok"] and c["status"] == "running"
    offers = [s for s in sent if "[INV-" in s["subject"] and s["to"] != "manager@example.com"]
    assert len(offers) == 6 and all(s["subject"] == f"Glowleaf collaboration for Vitamin C Glow Serum - [INV-00{i + 1}]" for i, s in enumerate(offers))
    assert "Vitamin C Glow Serum" in offers[0]["body"] and "₹10,000" in offers[0]["body"]
    cid = c["id"]
    reply(cid, "INV-001", "Yes, count me in!", 5)
    reply(cid, "INV-002", "I have 250k followers, need 18000", 6)
    reply(cid, "INV-003", "Count me in! You can't run my reel as a paid ad without an extra fee.", 7)
    reply(cid, "INV-004", "Not this time, sorry, I'm fully booked.", 8)
    reply(cid, "INV-005", "Please stop emailing me.", 9)
    reply(cid, "INV-002", "Okay, 11k works.", 12)
    # INV-006 stays silent: reminder at 40 min, closed at 80 min
    engine.tick(cid, now=T0 + dt.timedelta(minutes=41))
    assert any(s["subject"].endswith("[INV-006]") and "nudge" in s["body"] for s in sent)
    out = engine.tick(cid, now=T0 + dt.timedelta(minutes=82))
    assert out["status"] == "done"
    assert out["summary"].splitlines() == ["INV-001 | CONFIRMED | 10000", "INV-002 | CONFIRMED | 11000",
                                           "INV-003 | ESCALATED | -", "INV-004 | DECLINED | -",
                                           "INV-005 | DECLINED | -", "INV-006 | NO_RESPONSE | -"]
    esc = [s for s in sent if s["subject"] == "ESCALATION [INV-003]"]
    assert len(esc) == 1 and esc[0]["to"] == "manager@example.com"
    summaries = [s for s in sent if s["subject"] == "Creator outreach summary"]
    assert len(summaries) == 1 and summaries[0]["body"].startswith("INV-001 | CONFIRMED | 10000\n")
    # opt-out: nothing after the opt-out reply
    assert not [s for s in sent if s["to"] == "meher.shah@example.com" and "stop" not in s["body"]][1:]
    assert out["finished_at"] <= (T0 + dt.timedelta(hours=2)).isoformat()


def test_every_email_subject_rule(sent):
    c = start()
    engine.tick(c["id"], now=T0 + dt.timedelta(minutes=200))
    for s in sent:
        assert (re.search(r"\[INV-\d+\]$", s["subject"]) or s["subject"].startswith("ESCALATION [INV-")
                or s["subject"] == config.SUMMARY_SUBJECT), s["subject"]


def test_hard_stop_closes_everything_within_two_hours():
    c = start()
    out = engine.tick(c["id"], now=T0 + dt.timedelta(minutes=config.HARD_STOP_MIN))
    assert out["status"] == "done" and set(i["state"] for i in out["invites"]) == {"NO_RESPONSE"}


def test_one_reminder_only(sent):
    c = start()
    for m in (41, 42, 60, 79):
        engine.tick(c["id"], now=T0 + dt.timedelta(minutes=m))
    reminders = [s for s in sent if s["subject"].endswith("[INV-001]") and "nudge" in s["body"]]
    assert len(reminders) == 1


def test_bad_file_sends_nothing_to_creators(sent):
    inv = demo_invites()
    inv[1][1] = "C999"
    out = start(invites=inv)
    assert not out["ok"] and out["status"] == "rejected"
    assert all(s["to"] == "manager@example.com" for s in sent)
    assert sent and "nothing was sent" in sent[0]["subject"]


def test_opted_out_creator_is_skipped_next_campaign(sent):
    c = start()
    reply(c["id"], "INV-005", "Unsubscribe me please", 3)
    sent.clear()
    c2 = start()
    assert not [s for s in sent if s["to"] == "meher.shah@example.com"]
    inv = next(i for i in c2["invites"] if i["invite_id"] == "INV-005")
    assert inv["state"] == "DECLINED"


def test_reply_after_close_does_nothing(sent):
    c = start()
    reply(c["id"], "INV-001", "No thanks", 3)
    n = len(sent)
    out = reply(c["id"], "INV-001", "Actually yes!", 4)
    assert len(sent) == n
    assert next(i for i in out["invites"] if i["invite_id"] == "INV-001")["state"] == "DECLINED"


def test_never_offers_above_max(sent):
    c = start()
    reply(c["id"], "INV-001", "I want 50000", 3)
    reply(c["id"], "INV-001", "50000 or nothing", 4)
    for s in sent:
        if s["to"] == "riya.kapoor@example.com":
            assert "₹50,000" not in s["body"] or "Fee" not in s["body"]
    assert "INV-001 | DECLINED | -" in engine.view(engine.load(c["id"]))["summary"]


def test_lease_blocks_parallel_tick():
    c = start()
    from glowleaf.store import get_store
    assert get_store().try_lease(c["id"])
    assert engine.tick(c["id"], now=T0 + dt.timedelta(minutes=1)).get("busy")
    get_store().release(c["id"])


def test_subject_id_first_switch(monkeypatch, sent):
    from glowleaf import config
    monkeypatch.setattr(config, "SUBJECT_ID_FIRST", True)
    start()
    assert sent[0]["subject"] == "[INV-001] Glowleaf collaboration for Vitamin C Glow Serum"
