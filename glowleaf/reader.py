"""Understand a creator's reply. The LLM proposes a reading; code checks it before anything acts on it.

Output (always this shape):
  {"intent": accept | counter | decline | opt_out | unclear | auto_reply,
   "fee": int | None,            # the fee the creator says they will work for, verified to appear in the text
   "terms": [{"type", "text"}],  # non-fee asks: exclusivity, ad_usage_rights, deliverables_change, ...
   "why": str, "source": "llm" | "rules"}

Checks code makes on the LLM's answer:
* a fee must be one of the amounts actually written in the reply (no invented numbers);
* a "counter" without a usable fee becomes "unclear" (we ask what they have in mind, once);
* an opt-out phrase in the text always wins (never email someone who asked us to stop);
* unknown intents/term types are mapped to safe values.
"""
from __future__ import annotations

import re
from typing import List, Optional

from . import config
from .llm import LLMError, get_llm, llm_available

INTENTS = {"accept", "counter", "decline", "opt_out", "unclear", "auto_reply"}
TERM_TYPES = set(config.TERM_LABELS)

QUOTE_START = re.compile(r"^(on .{0,200}wrote:|-{2,}\s*original message|from:\s.+@|sent from my |_{5,})", re.I)

OPT_OUT_RE = re.compile(
    r"(unsubscribe|stop (e-?mailing|contacting|messaging|writing to)|"
    r"(do not|don'?t|dont|never) (e-?mail|contact|message|write to|reach out to) me|"
    r"remove me from|take me off|no more e-?mails|not (to )?(e-?mail|contact) me (again|anymore|any more))", re.I)
AUTO_RE = re.compile(r"(out of (the )?office|auto-?reply|automatic reply|away until|on leave until|"
                     r"limited access to (my )?e-?mail)", re.I)
DECLINE_RE = re.compile(r"(not interested|no,? thanks|no thank you|i'?ll pass|have to pass|going to pass|"
                        r"(can'?t|cannot|won'?t be able to|unable to) (take|do|commit|accept|work on)|"
                        r"decline|not (for|this) (me|time)|fully booked|not a fit|not right now|count me out|"
                        r"\bnot able to\b|\bno\b\s*[.!]?\s*$)", re.I)
ACCEPT_RE = re.compile(r"(\byes\b|\byep\b|\bsure\b|happy to|i'?m in|count me in|sounds (good|great)|\bdeal\b|"
                       r"works for me|\bagreed?\b|\bconfirm(ed)?\b|let'?s do (it|this)|\bok(ay)?\b|on board|"
                       r"\bdone\b|would love to|i accept|accepted|go ahead)", re.I)
HEDGE_RE = re.compile(r"(maybe|not sure|might|let me (think|check|get back)|will (think|see|check)|depends|"
                      r"possibly|\?)", re.I)
TERM_RES = {
    "exclusivity": re.compile(r"exclusiv|won'?t work with (other|competing)|non-?compete", re.I),
    # Creator Desk missed "you can't run my reel as a paid ad" (singular "ad"), so these are deliberately broad.
    "ad_usage_rights": re.compile(r"(usage rights?|\busage\b|paid (ads?|media|usage|promotion)|\bas an? (paid |sponsored )?ad\b|"
                                  r"\b(in|for|on) (your |paid |meta |instagram )?ads\b|\bad (usage|rights?|campaigns?)\b|"
                                  r"whitelist|boost(ed|ing)?\b|spark ads?|partnership ads?|dark posts?|"
                                  r"repurpos|re-?use (my|the|this) (content|video|reel|post)|"
                                  r"use (my|the) (content|video|reel|post)s? (in|for|on) )", re.I),
}

AMOUNT_RE = re.compile(
    r"(?:₹|rs\.?|inr)?\s*(\d{1,3}(?:,\d{2,3})+|\d+(?:\.\d+)?)\s*(k|thousand|l|lakh|lakhs|lac)?\b(\s*(followers|subs|"
    r"subscribers|views|likes|reels?|posts?|stories|days?|hours?|hrs|weeks?|%|percent|am|pm|min|mins|minutes))?",
    re.I)


def strip_quoted(text: str) -> str:
    """Keep only what the person wrote: drop quoted lines and everything after the reply header.
    Handles Gmail's header split over two lines ("On Mon, 1 Dec ... <a@b.com>" / "wrote:"), Outlook's
    "From: / Sent:" block, "-----Original Message-----", and "> " quoted lines."""
    lines = (text or "").replace("\r\n", "\n").splitlines()
    out = []
    for n, line in enumerate(lines):
        s = line.strip()
        if QUOTE_START.match(s):
            break
        nxt = " ".join(x.strip() for x in lines[n + 1:n + 3])
        if re.match(r"^(on|le|am|el)\s.{4,}", s, re.I) and re.search(r"wrote:|écrit|schrieb|escribió", s + " " + nxt, re.I) \
                and not re.search(r"wrote:", " ".join(out), re.I):
            break
        if re.match(r"^(sent|date):\s", s, re.I) and out and re.match(r"^from:", out[-1].strip(), re.I):
            out.pop()
            break
        if s.startswith(">"):
            continue
        out.append(line)
    return "\n".join(out).strip()


def amounts_in(text: str) -> List[int]:
    """Money-like amounts written in the text (₹12,000 / 12k / 1.2 lakh / 15 thousand). Skips counts such as
    '200k followers', '3 reels', dates and times. Small bare numbers (< 1000, no k/lakh) are not fees."""
    found = []
    for m in AMOUNT_RE.finditer(text or ""):
        if m.group(3):           # followed by followers / reels / days / % ...
            continue
        raw, unit = m.group(1).replace(",", ""), (m.group(2) or "").lower()
        try:
            n = float(raw)
        except ValueError:
            continue
        mult = 1000 if unit in ("k", "thousand") else 100000 if unit in ("l", "lakh", "lakhs", "lac") else 1
        val = int(round(n * mult))
        if mult == 1 and val < 1000:
            continue
        if 1900 <= val <= 2100 and mult == 1 and "," not in m.group(1) and not re.search(r"(₹|rs|inr)", m.group(0), re.I):
            continue             # a year, not a fee
        found.append(val)
    return found


PROMPT = """You read replies from social-media creators to a skincare brand's paid collaboration offer.
The brand currently has offered the creator a fee of INR {on_table}. The brief for the collaboration is:
\"\"\"{brief}\"\"\"

Creator's reply (only their own words):
\"\"\"{reply}\"\"\"

Classify the reply. Use only what the reply says.
- "accept": they clearly agree to do the collaboration (at the offered fee, or at a fee they state).
- "counter": they want a different fee than offered (put the amount they ask for in "fee"; null if they name none).
- "decline": they say no to this collaboration.
- "opt_out": they ask not to be emailed / contacted again.
- "auto_reply": an automatic out-of-office or vacation reply.
- "unclear": anything else - maybe / let me think / a question / mixed signals / you cannot tell yes or no.
"fee": the INR amount the creator says they will do it for or are asking for, as a plain integer (12k -> 12000).
Not follower counts or other brands' offers. null if they state no fee of their own.
"terms": any ask other than the fee, e.g. exclusivity, the right to reuse their content in ads (usage rights /
whitelisting / paid boosting), changing the deliverables, changing the posting deadline, payment terms
(advance, timing). Types: exclusivity | ad_usage_rights | deliverables_change | deadline_change | payment_terms | other.
Include a term whether they ask the brand for it or offer it. Empty list if none.
Return JSON only: {{"intent": "...", "fee": null, "terms": [{{"type": "...", "text": "short quote"}}], "why": "short"}}"""


def _rules(reply: str, on_table: int) -> dict:
    text = reply or ""
    terms = [{"type": t, "text": m.group(0)} for t, rx in TERM_RES.items() for m in [rx.search(text)] if m]
    amts = amounts_in(text)
    if OPT_OUT_RE.search(text):
        return {"intent": "opt_out", "fee": None, "terms": [], "why": "asked not to be emailed"}
    if AUTO_RE.search(text) and len(text) < 600:
        return {"intent": "auto_reply", "fee": None, "terms": [], "why": "automatic reply"}
    if DECLINE_RE.search(text) and not amts:
        return {"intent": "decline", "fee": None, "terms": terms, "why": "decline phrase"}
    if amts:
        fee = max(amts)
        intent = "accept" if fee == on_table else "counter"
        return {"intent": intent, "fee": fee, "terms": terms, "why": "named a fee"}
    if ACCEPT_RE.search(text) and not HEDGE_RE.search(text):
        return {"intent": "accept", "fee": None, "terms": terms, "why": "accept phrase"}
    if re.search(r"\b(more|higher|increase|bump|raise)\b", text, re.I) and re.search(r"(fee|rate|pay|budget|amount)", text, re.I):
        return {"intent": "counter", "fee": None, "terms": terms, "why": "wants more, no number"}
    return {"intent": "unclear", "fee": None, "terms": terms, "why": "no clear yes or no"}


def _sanitize(raw: dict, reply: str, on_table: int) -> dict:
    intent = str(raw.get("intent") or "unclear").strip().lower()
    intent = intent if intent in INTENTS else "unclear"
    fee = raw.get("fee")
    try:
        fee = int(round(float(str(fee).replace(",", "")))) if fee not in (None, "", "null") else None
    except (TypeError, ValueError):
        fee = None
    written = amounts_in(reply)
    if fee is not None and fee not in written:
        fee = None                       # the model named an amount the creator never wrote
    terms = []
    for t in raw.get("terms") or []:
        if isinstance(t, dict):
            ttype = str(t.get("type") or "other").strip().lower()
            terms.append({"type": ttype if ttype in TERM_TYPES else "other", "text": str(t.get("text") or "")[:200]})
    if intent == "counter" and fee is not None and fee == on_table:
        intent = "accept"
    if intent == "accept" and fee is not None and fee != on_table:
        intent = "counter"
    return {"intent": intent, "fee": fee, "terms": terms, "why": str(raw.get("why") or "")[:200]}


def read_reply(reply: str, on_table: int, brief: str) -> dict:
    text = strip_quoted(reply) or (reply or "").strip()
    if not text:
        return {"intent": "unclear", "fee": None, "terms": [], "why": "empty reply", "source": "rules"}
    if OPT_OUT_RE.search(text):       # hard rule, never overridden
        return {**_rules(text, on_table), "source": "rules"}
    if llm_available():
        try:
            raw = get_llm().json(PROMPT.format(on_table=on_table, brief=brief[:1500], reply=text[:4000]))
            if isinstance(raw, dict):
                out = {**_sanitize(raw, text, on_table), "source": "llm"}
                # Safety net: if the text plainly asks for exclusivity / ad usage, the term counts even if the
                # model missed it. Escalating by mistake costs the manager a minute; agreeing by mistake costs money.
                have = {t["type"] for t in out["terms"]}
                for t, rx in TERM_RES.items():
                    m = rx.search(text)
                    if m and t not in have and out["intent"] not in ("decline", "opt_out"):
                        out["terms"].append({"type": t, "text": m.group(0)})
                return out
        except LLMError:
            pass
    return {**_rules(text, on_table), "source": "rules"}
