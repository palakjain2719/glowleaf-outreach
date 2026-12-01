"""The negotiation rules from the brief, as one pure function. No I/O, no LLM: same input, same decision.

  offer the standard fee
  creator names a fee <= max            -> CONFIRMED at that fee
  creator names a fee  > max, 1st time  -> come back once with the max
  creator still wants more than max     -> polite no -> DECLINED
  clear yes                             -> CONFIRMED at the fee on the table
  asks for something the brief doesn't cover (exclusivity, ad usage, ...) -> ESCALATED, neither yes nor no
  unclear                               -> ask once; unclear again -> DECLINED
  no                                    -> DECLINED;  "don't email me" -> DECLINED + never emailed again
  silence                               -> one reminder, then NO_RESPONSE   (timers live in engine.py)
"""
from __future__ import annotations

from typing import List

from . import config


def uncovered_terms(terms: List[dict], brief: str) -> List[dict]:
    """Terms the brief doesn't already mention. Exclusivity/ad usage are covered if the brief names them."""
    text = (brief or "").lower()
    out = []
    for t in terms:
        keys = config.TERM_KEYWORDS.get(t["type"])
        if keys and any(k in text for k in keys):
            continue
        out.append(t)
    return out


def decide(inv: dict, reading: dict) -> dict:
    """Returns {"action", "status"?, "fee"?, "creator_email"?, "manager_email"?, "updates", "note"}.

    action: ignore | wait | close
    creator_email: template name to send to the creator (or None)
    status: CONFIRMED / DECLINED / ESCALATED when the invitation closes
    """
    intent, fee = reading["intent"], reading.get("fee")
    on_table, mx = inv["on_table"], inv["max_fee"]
    brief = f"{inv.get('deliverables', '')} {inv.get('campaign', '')} {inv.get('product', '')}"
    extra = uncovered_terms(reading.get("terms") or [], brief)

    if intent == "auto_reply":
        return {"action": "ignore", "note": "automatic reply, still waiting"}
    if intent == "opt_out":
        return {"action": "close", "status": config.DECLINED, "creator_email": None, "opt_out": True,
                "note": "asked not to be emailed again; no further emails sent"}
    if intent == "decline":
        return {"action": "close", "status": config.DECLINED, "creator_email": "decline_ack", "note": "declined"}
    if extra:
        labels = ", ".join(config.TERM_LABELS.get(t["type"], t["type"]) for t in extra)
        return {"action": "close", "status": config.ESCALATED, "creator_email": "hold", "manager_email": "escalation",
                "terms": extra, "fee_asked": fee, "note": f"needs your call: {labels}"}
    if intent == "accept":
        agreed = fee if fee is not None else on_table
        if agreed > mx:     # cannot happen after sanitising, but never confirm above the approved max
            intent = "counter"
            fee = agreed
        else:
            return {"action": "close", "status": config.CONFIRMED, "fee": agreed, "creator_email": "confirm",
                    "note": f"agreed at {agreed}"}
    if intent == "counter":
        if fee is None:
            return _unclear(inv, wanted_fee_number=True)
        if fee <= mx:
            return {"action": "close", "status": config.CONFIRMED, "fee": fee, "creator_email": "confirm",
                    "note": f"asked for {fee}, within the approved max {mx}"}
        if not inv.get("countered"):
            return {"action": "wait", "creator_email": "counter", "fee": mx,
                    "updates": {"on_table": mx, "countered": True, "waiting_for": "counter"},
                    "note": f"asked for {fee}, above max {mx}; offered the max once"}
        return {"action": "close", "status": config.DECLINED, "creator_email": "polite_no", "fee": mx,
                "note": f"still wanted {fee} after the max of {mx}; politely declined"}
    return _unclear(inv)


def _unclear(inv: dict, wanted_fee_number: bool = False) -> dict:
    if not inv.get("clarified"):
        return {"action": "wait", "creator_email": "clarify", "wanted_fee_number": wanted_fee_number,
                "updates": {"clarified": True, "waiting_for": "clarification"},
                "note": "reply was unclear; asked once for clarification"}
    return {"action": "close", "status": config.DECLINED, "creator_email": "close_unclear",
            "note": "still unclear after one clarification; treated as a no"}
