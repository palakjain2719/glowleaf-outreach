"""Every email the system sends, as fixed templates. Code fills them; the LLM never writes an email,
so no email can promise a fee, a right or a date the rules didn't allow.

Creator emails always carry the invite ID in the subject ("... - [INV-001]", or "[INV-001] ..." with SUBJECT_ID_FIRST=1).
Escalations use exactly "ESCALATION [INV-004]" and the wrap-up uses exactly "Creator outreach summary", as the brief asks.
"""
from __future__ import annotations

from typing import Dict, List

from . import config


class SendBlocked(RuntimeError):
    """A safety check refused an email. The engine records it instead of sending."""


def inr(n) -> str:
    """12000 -> ₹12,000 (Indian grouping)."""
    if n is None:
        return "-"
    s = str(int(n))
    if len(s) <= 3:
        return "₹" + s
    head, tail = s[:-3], s[-3:]
    groups = []
    while len(head) > 2:
        groups.insert(0, head[-2:])
        head = head[:-2]
    if head:
        groups.insert(0, head)
    return "₹" + ",".join(groups) + "," + tail


def first_name(inv: dict) -> str:
    return (inv.get("name") or "there").split()[0]


def creator_subject(inv: dict) -> str:
    """Same subject on every email in the thread, so creator and manager can find it by the invite ID."""
    text = f"Glowleaf collaboration for {inv['product']}"
    tag = f"[{inv['invite_id']}]"
    return f"{tag} {text}" if config.SUBJECT_ID_FIRST else f"{text} - {tag}"


def _brief(inv: dict) -> str:
    return (f"Campaign: {inv['campaign']}\nProduct: {inv['product']}\nWhat we'd love from you: {inv['deliverables']}\n"
            f"Posting deadline: {inv['posting_deadline']}")


SIGN = f"\n\nWarm regards,\nTeam {config.BRAND}"


def invite(inv: dict, fee: int) -> str:
    return (f"Hi {first_name(inv)},\n\nWe love your {inv.get('niche') or ''} content and would like you on our next campaign."
            .replace("your  content", "your content") +
            f"\n\n{_brief(inv)}\nFee: {inr(fee)}\n\n"
            "Just reply to this email with a yes to lock it in. If you have questions or a different fee in mind, "
            "reply and tell us." + SIGN)


def reminder(inv: dict, fee: int) -> str:
    return (f"Hi {first_name(inv)},\n\nA quick nudge on our collaboration offer below. We're locking the creator "
            f"line-up today.\n\n{_brief(inv)}\nFee: {inr(fee)}\n\nA one-line yes or no is all we need." + SIGN)


def counter(inv: dict, fee: int) -> str:
    return (f"Hi {first_name(inv)},\n\nThanks for coming back to us. The most we can offer for this collaboration is "
            f"{inr(fee)}, and that is our final number for this campaign.\n\nIf {inr(fee)} works for you, reply with "
            "a yes and we'll confirm right away." + SIGN)


def confirm(inv: dict, fee: int) -> str:
    return (f"Hi {first_name(inv)},\n\nWonderful, you're confirmed! Here's what we agreed:\n\n{_brief(inv)}\n"
            f"Agreed fee: {inr(fee)}\n\nOur brand manager will follow up with the product and posting details." + SIGN)


def polite_no(inv: dict, fee: int) -> str:
    return (f"Hi {first_name(inv)},\n\nThank you for considering this. {inr(fee)} is the most we can do for this "
            "campaign, so we'll have to sit this one out together. We'd love to work with you on a future campaign." + SIGN)


def clarify(inv: dict, fee: int, wanted_fee_number: bool = False) -> str:
    ask = ("Could you tell us the fee you have in mind, as a number?" if wanted_fee_number else
           f"Could you confirm whether you'd like to do this collaboration at {inr(fee)}? A simple yes or no is perfect.")
    return (f"Hi {first_name(inv)},\n\nThanks for your reply. We just want to be sure we've understood you.\n\n"
            f"{_brief(inv)}\nFee: {inr(fee)}\n\n{ask}" + SIGN)


def close_unclear(inv: dict) -> str:
    return (f"Hi {first_name(inv)},\n\nThanks for getting back to us. As we couldn't confirm the collaboration, we'll "
            "close this one for now. We'd love to work with you on a future campaign." + SIGN)


def decline_ack(inv: dict) -> str:
    return (f"Hi {first_name(inv)},\n\nThanks for letting us know. We'd love to work with you on a future campaign."
            + SIGN)


def hold(inv: dict) -> str:
    return (f"Hi {first_name(inv)},\n\nThanks for your reply. Part of your request needs a decision from our brand "
            "manager, so we've passed it on. They'll get back to you directly." + SIGN)


def term_lines(terms: List[dict]) -> str:
    return "\n".join(f"- {config.TERM_LABELS.get(t['type'], t['type'])}: \"{t.get('text', '')}\"" for t in terms) or "-"


def escalation(inv: dict, terms: List[dict], reply_text: str, on_table: int, fee_asked) -> Dict[str, str]:
    fee_line = (f"Fee they asked for: {inr(fee_asked)} (approved range {inr(inv['standard_fee'])} to {inr(inv['max_fee'])})"
                if fee_asked else f"Fee on the table: {inr(on_table)} (approved max {inr(inv['max_fee'])})")
    body = (f"{inv['invite_id']} needs your decision.\n\n"
            f"Creator: {inv['name']} ({inv['creator_id']}, {inv['email']})\n{_brief(inv)}\n{fee_line}\n\n"
            f"They asked for something the brief doesn't cover:\n{term_lines(terms)}\n\n"
            "The system has neither agreed to this nor turned it down. It told the creator you will get back to "
            "them, and it will not email them about this invitation again.\n\n"
            f"Their reply:\n\"\"\"\n{reply_text.strip()[:2000]}\n\"\"\"\n\nReply to {inv['email']} directly to close it.")
    return {"subject": f"ESCALATION [{inv['invite_id']}]", "body": body}


def summary_body(rows: List[dict]) -> str:
    """One line per invitation, exactly 'INV-001 | CONFIRMED | 12000'. Notes follow after a blank line."""
    lines = [f"{r['invite_id']} | {r['status']} | {r['fee'] if r['fee'] is not None else '-'}" for r in rows]
    notes = [f"{r['invite_id']}: {r['name']} - {r['note']}" for r in rows if r.get("note")]
    body = "\n".join(lines)
    if notes:
        body += "\n\nNotes\n" + "\n".join(notes)
    return body


def rejection(errors: List[str], filename: str) -> Dict[str, str]:
    body = (f"The creator roster {filename or ''} could not be used, so no emails were sent to any creator.\n\n"
            "What needs fixing:\n" + "\n".join(f"- {e}" for e in errors) +
            "\n\nFix the file and upload it again.")
    return {"subject": "Creator outreach: upload rejected, nothing was sent", "body": body}
