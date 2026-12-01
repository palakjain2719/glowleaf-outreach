"""The campaign loop: upload -> check -> send offers -> read replies -> apply rules -> timers -> one summary.

Everything that changes a campaign goes through `tick()` (or `upload()`), under a lease, so two ticks
(cron, the browser, the API) never send the same email twice.
"""
from __future__ import annotations

import datetime as dt
import uuid
from typing import Callable, Dict, List, Optional

from . import config, emails
from .mailer import GmailMailer, MirrorMailer, OutboxMailer
from .reader import read_reply, strip_quoted
from .roster import parse_roster
from .rules import decide
from .store import get_store
from .util import iso, parse_iso, utcnow

OPEN = "WAITING"
TERMINAL = {config.CONFIRMED, config.DECLINED, config.NO_RESPONSE, config.ESCALATED}

_mailer_factory: Optional[Callable[[str], object]] = None


def set_mailer_factory(f: Optional[Callable[[str], object]]) -> None:
    """Tests inject fake mailers here."""
    global _mailer_factory
    _mailer_factory = f


def mailer_for(mode: str, c: Optional[dict] = None):
    if _mailer_factory:
        return _mailer_factory(mode)
    if mode == "live":
        return GmailMailer()
    if c and c.get("mirror_to") and config.secret("RESEND_API_KEY"):
        return MirrorMailer(c["mirror_to"])
    return OutboxMailer()


def mirror_available() -> bool:
    return bool(config.secret("RESEND_API_KEY") and config.secret("DEMO_INBOX"))


def gmail_connected() -> bool:
    try:
        from .google import status
        return bool(status().get("connected"))
    except Exception:  # noqa: BLE001
        return False


# ---------------------------------------------------------------- clock (sandbox campaigns can fast-forward)
def now_for(c: dict, real_now: Optional[dt.datetime] = None) -> dt.datetime:
    base = real_now or utcnow()
    return base + dt.timedelta(minutes=c.get("clock_offset_min", 0)) if c.get("mode") == "sandbox" else base


# ---------------------------------------------------------------- persistence
def save(c: dict) -> None:
    get_store().put("campaigns", c["id"], c)


def load(cid: str) -> Optional[dict]:
    return get_store().get("campaigns", cid)


def list_campaigns() -> List[dict]:
    rows = sorted(get_store().all("campaigns").values(), key=lambda c: c.get("created_at", ""), reverse=True)
    return rows


def suppressed(email: str) -> bool:
    return get_store().get("suppress", email.lower()) is not None


def _event(c: dict, at: dt.datetime, text: str, invite_id: str = "") -> None:
    c.setdefault("events", []).append({"at": iso(at), "invite_id": invite_id, "text": text})


def _log(inv: dict, at: dt.datetime, direction: str, kind: str, subject: str = "", text: str = "", to: str = "") -> None:
    inv.setdefault("history", []).append({"at": iso(at), "dir": direction, "kind": kind, "to": to,
                                          "subject": subject, "text": text})


# ---------------------------------------------------------------- sending (every email passes these checks)
def _send(c: dict, mailer, at: dt.datetime, to: str, subject: str, body: str, kind: str,
          inv: Optional[dict] = None, fee: Optional[int] = None) -> bool:
    try:
        if inv is not None and to == inv["email"]:
            if suppressed(to) or inv.get("opted_out"):
                raise emails.SendBlocked(f"{to} asked not to be emailed")
            if not subject.startswith(f"[{inv['invite_id']}]"):
                raise emails.SendBlocked("creator email subject must start with the invite ID")
            if fee is not None and fee > inv["max_fee"]:
                raise emails.SendBlocked(f"fee {fee} is above the approved max {inv['max_fee']}")
            if kind == "reminder" and inv.get("reminded_count", 0) >= 1:
                raise emails.SendBlocked("a reminder was already sent")
        thread = inv.get("thread_id") if (inv is not None and to == inv["email"]) else None
        reply_to = inv.get("last_message_id") if thread else None
        res = mailer.send(to, subject, body, thread_id=thread, reply_to_message_id=reply_to)
    except emails.SendBlocked as e:
        _event(c, at, f"blocked {kind} to {to}: {e}", inv["invite_id"] if inv else "")
        return False
    except Exception as e:  # noqa: BLE001 - a failed send is recorded, never crashes the run
        _event(c, at, f"could not send {kind} to {to}: {type(e).__name__}: {str(e)[:160]}", inv["invite_id"] if inv else "")
        c.setdefault("send_errors", 0)
        c["send_errors"] += 1
        if inv is not None:
            _log(inv, at, "out", kind + "_failed", subject, f"send failed: {str(e)[:200]}", to)
        return False
    entry = {"at": iso(at), "to": to, "subject": subject, "body": body, "kind": kind,
             "invite_id": inv["invite_id"] if inv else ""}
    c.setdefault("outbox", []).append(entry)
    if inv is not None:
        _log(inv, at, "out", kind, subject, body, to)
        inv.setdefault("sent_ids", []).append(res.get("id"))
        if to == inv["email"]:
            inv["thread_id"] = inv.get("thread_id") or res.get("threadId")
            inv["last_message_id"] = res.get("message_id") or inv.get("last_message_id")
            inv["last_outbound_at"] = iso(at)
    return True


def _creator_email(c, mailer, at, inv, template: str, fee: Optional[int] = None, **kw) -> bool:
    if template in ("invite", "reminder", "counter", "confirm", "polite_no", "clarify"):
        body = getattr(emails, template)(inv, fee, **kw) if template == "clarify" else getattr(emails, template)(inv, fee)
    else:
        body = getattr(emails, template)(inv)
    return _send(c, mailer, at, inv["email"], emails.creator_subject(inv), body, template, inv=inv,
                 fee=fee if template in ("invite", "reminder", "counter", "confirm", "clarify") else None)


def _close(c: dict, inv: dict, at: dt.datetime, status: str, fee: Optional[int], note: str) -> None:
    inv["state"] = status
    inv["final_fee"] = fee if status == config.CONFIRMED else None
    inv["note"] = note
    inv["closed_at"] = iso(at)
    _event(c, at, f"{status}: {note}", inv["invite_id"])


# ---------------------------------------------------------------- upload
def upload(data: bytes, filename: str = "", mode: Optional[str] = None, launch: bool = True,
           now: Optional[dt.datetime] = None, mirror: bool = False) -> dict:
    """Check the file; if it is sound, create the campaign and (by default) send every offer.
    If it isn't, tell the manager(s) what's wrong and send nothing to creators."""
    now = now or utcnow()
    mode = (mode or ("live" if gmail_connected() else "sandbox")).lower()
    if mode not in ("live", "sandbox"):
        mode = "sandbox"
    parsed = parse_roster(data, filename)
    cid = now.strftime("%Y%m%d-%H%M%S-") + uuid.uuid4().hex[:4]
    c = {"id": cid, "file_name": filename, "created_at": iso(now), "mode": mode, "clock_offset_min": 0,
         "warnings": parsed["warnings"], "errors": parsed["errors"], "events": [], "outbox": [],
         "mirror_to": config.secret("DEMO_INBOX") if (mirror and mode == "sandbox" and mirror_available()) else ""}
    if not parsed["ok"]:
        c["status"] = "rejected"
        managers = sorted({inv["manager_email"] for inv in parsed["invites"] if inv.get("manager_email")})
        c["managers"] = managers
        c["invites"] = {}
        if mode == "live" and not gmail_connected():
            mode = c["mode"] = "sandbox"
        mailer = _safe_mailer(c, mode)
        msg = emails.rejection(parsed["errors"], filename)
        for m in managers:
            _send(c, mailer, now, m, msg["subject"], msg["body"], "rejection")
        _event(c, now, f"upload rejected ({len(parsed['errors'])} problem(s)); nothing sent to creators")
        save(c)
        return view(c)
    if mode == "live" and not gmail_connected():
        c["status"] = "rejected"
        c["invites"] = {}
        c["errors"] = ["Live mode needs a connected Gmail account. Connect Gmail, or upload in sandbox mode."]
        save(c)
        return view(c)

    c["status"] = "ready"
    c["managers"] = sorted({inv["manager_email"] for inv in parsed["invites"]})
    c["invites"] = {}
    for inv in parsed["invites"]:
        c["invites"][inv["invite_id"]] = {**inv, "state": "NEW", "on_table": inv["standard_fee"], "countered": False,
                                          "clarified": False, "reminded_count": 0, "waiting_for": "offer",
                                          "processed_ids": [], "sent_ids": [], "history": [], "final_fee": None,
                                          "note": ""}
    c["order"] = [inv["invite_id"] for inv in parsed["invites"]]
    _event(c, now, f"roster accepted: {len(c['order'])} invitation(s), mode {mode}")
    save(c)
    if launch:
        return start(cid, now=now)
    return view(c)


def _safe_mailer(c: dict, mode: str):
    try:
        return mailer_for(mode, c)
    except Exception as e:  # noqa: BLE001 - e.g. Gmail token expired: fall back to the outbox and say so
        _event(c, utcnow(), f"Gmail unavailable ({type(e).__name__}: {str(e)[:120]}); using the in-app outbox")
        return OutboxMailer()


def start(cid: str, now: Optional[dt.datetime] = None) -> dict:
    """Send the offer to every invitation (the human gate in the UI is the 'Send offers' button)."""
    store = get_store()
    if not store.try_lease(cid):
        c = load(cid)
        return view(c) if c else {"ok": False, "errors": ["campaign not found"]}
    try:
        c = load(cid)
        if c is None:
            return {"ok": False, "errors": ["campaign not found"]}
        if c["status"] != "ready":
            return view(c)
        at = now_for(c, now)
        mailer = _safe_mailer(c, c["mode"])
        c["status"] = "running"
        c["launched_at"] = iso(at)
        for iid in c["order"]:
            inv = c["invites"][iid]
            if suppressed(inv["email"]):
                inv["opted_out"] = True
                _close(c, inv, at, config.DECLINED, None, "asked earlier not to be emailed; not contacted")
                continue
            ok = _creator_email(c, mailer, at, inv, "invite", inv["standard_fee"])
            inv["state"] = OPEN
            if not ok:
                inv["last_outbound_at"] = iso(at)   # timers still close it, so nothing is left hanging
        _event(c, at, "offers sent" + (" (copies to the demo inbox)" if c.get("mirror_to") else ""))
        _mirror_errors(c, mailer, at)
        _maybe_finish(c, mailer, at)
        save(c)
        return view(c)
    finally:
        store.release(cid)


# ---------------------------------------------------------------- replies
def apply_reply(c: dict, mailer, inv: dict, text: str, at: dt.datetime, msg_id: str = "") -> dict:
    """Read one reply and act on it. Returns the reading + decision (for the UI and tests)."""
    if msg_id:
        if msg_id in inv["processed_ids"]:
            return {"skipped": "already processed"}
        inv["processed_ids"].append(msg_id)
    clean = strip_quoted(text) or text.strip()
    _log(inv, at, "in", "reply", "", clean)
    if inv["state"] in TERMINAL:
        _event(c, at, f"reply after the invitation closed ({inv['state']}); no action", inv["invite_id"])
        return {"skipped": f"already {inv['state']}"}
    brief = f"{inv['deliverables']} (campaign {inv['campaign']}, product {inv['product']}, post by {inv['posting_deadline']})"
    reading = read_reply(clean, inv["on_table"], brief)
    d = decide(inv, reading)
    _event(c, at, f"reply read as {reading['intent']}" + (f" ({reading['fee']})" if reading.get("fee") else "") +
           f" [{reading['source']}] -> {d.get('status') or d['action']}: {d.get('note', '')}", inv["invite_id"])
    inv.setdefault("readings", []).append({"at": iso(at), **reading, "decision": d.get("status") or d["action"]})
    if d["action"] == "ignore":
        return {"reading": reading, "decision": d}
    if d.get("opt_out"):
        inv["opted_out"] = True
        get_store().put("suppress", inv["email"].lower(), {"at": iso(at), "invite_id": inv["invite_id"],
                                                           "campaign": c["id"]})
    if d.get("updates"):
        inv.update(d["updates"])
    if d.get("creator_email"):
        kw = {"wanted_fee_number": True} if d.get("wanted_fee_number") else {}
        fee = d.get("fee") if d.get("fee") is not None else inv["on_table"]
        _creator_email(c, mailer, at, inv, d["creator_email"], fee, **kw)
    if d.get("manager_email") == "escalation":
        msg = emails.escalation(inv, d.get("terms") or [], clean, inv["on_table"], d.get("fee_asked"))
        _send(c, mailer, at, inv["manager_email"], msg["subject"], msg["body"], "escalation", inv=inv)
    if d["action"] == "close":
        _close(c, inv, at, d["status"], d.get("fee"), d.get("note", ""))
    else:
        inv["last_outbound_at"] = iso(at)
    return {"reading": reading, "decision": d}


# ---------------------------------------------------------------- the loop
def tick(cid: str, now: Optional[dt.datetime] = None, injected: Optional[Dict[str, str]] = None) -> dict:
    """Pull new replies, apply rules, fire reminders / timeouts, send the summary when everything is closed.
    `injected` = {invite_id: reply_text} for sandbox replies typed into the app."""
    store = get_store()
    if not store.try_lease(cid):
        c = load(cid)
        out = view(c) if c else {"ok": False, "errors": ["campaign not found"]}
        out["busy"] = True
        return out
    try:
        c = load(cid)
        if c is None:
            return {"ok": False, "errors": ["campaign not found"]}
        results = {}
        if c["status"] != "running":
            return view(c)
        at = now_for(c, now)
        mailer = _safe_mailer(c, c["mode"])
        # 1. typed / posted replies
        for iid, text in (injected or {}).items():
            inv = c["invites"].get(iid)
            if inv is not None and (text or "").strip():
                results[iid] = apply_reply(c, mailer, inv, text, at, msg_id="manual-" + uuid.uuid4().hex[:8])
        # 2. replies in Gmail
        if getattr(mailer, "live", False):
            since = int(parse_iso(c["launched_at"]).timestamp()) - 60
            for iid in c["order"]:
                inv = c["invites"][iid]
                if inv["state"] != OPEN:
                    continue
                try:
                    msgs = mailer.replies(inv, since)
                except Exception as e:  # noqa: BLE001
                    _event(c, at, f"could not read Gmail: {type(e).__name__}: {str(e)[:120]}", iid)
                    continue
                for m in msgs:
                    if m["id"] in inv["processed_ids"] or inv["state"] != OPEN:
                        continue
                    results[iid] = apply_reply(c, mailer, inv, m["text"], m["at"] if m["at"] <= at else at, m["id"])
        # 3. timers
        _timers(c, mailer, at)
        _maybe_finish(c, mailer, at)
        _mirror_errors(c, mailer, at)
        c["last_tick_at"] = iso(at)
        save(c)
        out = view(c)
        if results:
            out["results"] = results
        return out
    finally:
        store.release(cid)


def _timers(c: dict, mailer, at: dt.datetime) -> None:
    launched = parse_iso(c["launched_at"])
    hard_stop = launched + dt.timedelta(minutes=config.HARD_STOP_MIN)
    for iid in c["order"]:
        inv = c["invites"][iid]
        if inv["state"] != OPEN:
            continue
        last = parse_iso(inv.get("last_outbound_at") or c["launched_at"])
        silent = at - last
        if at >= hard_stop:
            _close(c, inv, at, config.NO_RESPONSE, None, "no reply by the two-hour cut-off")
        elif inv["reminded_count"] == 0 and silent >= dt.timedelta(minutes=config.REMINDER_AFTER_MIN):
            if _creator_email(c, mailer, at, inv, "reminder", inv["on_table"]):
                inv["reminded_count"] = 1
                _event(c, at, "reminder sent", iid)
            else:
                inv["reminded_count"] = 1     # never retry a reminder in a loop
                inv["last_outbound_at"] = iso(at)
        elif inv["reminded_count"] >= 1 and silent >= dt.timedelta(minutes=config.GIVE_UP_AFTER_MIN):
            note = {"offer": "no reply to the offer or the reminder",
                    "counter": "no reply after we offered the max",
                    "clarification": "no reply to our clarification question"}.get(inv.get("waiting_for"), "no reply")
            _close(c, inv, at, config.NO_RESPONSE, None, note)


def summary_rows(c: dict, manager: Optional[str] = None) -> List[dict]:
    rows = []
    for iid in c.get("order", []):
        inv = c["invites"][iid]
        if manager and inv["manager_email"] != manager:
            continue
        status = inv["state"] if inv["state"] in TERMINAL else "PENDING"
        rows.append({"invite_id": iid, "status": status, "fee": inv.get("final_fee") if status == config.CONFIRMED else None,
                     "name": inv["name"], "note": inv.get("note", "")})
    return rows


def summary_text(c: dict, manager: Optional[str] = None) -> str:
    rows = summary_rows(c, manager)
    return "\n".join(f"{r['invite_id']} | {r['status']} | {r['fee'] if r['fee'] is not None else '-'}" for r in rows)


def _mirror_errors(c: dict, mailer, at: dt.datetime) -> None:
    for e in getattr(mailer, "errors", [])[:3]:
        _event(c, at, f"inbox copy failed: {e}")
    if getattr(mailer, "errors", None):
        mailer.errors.clear()


def _maybe_finish(c: dict, mailer, at: dt.datetime) -> None:
    if c["status"] != "running" or any(c["invites"][i]["state"] not in TERMINAL for i in c["order"]):
        return
    for m in c["managers"]:
        rows = summary_rows(c, m)
        _send(c, mailer, at, m, config.SUMMARY_SUBJECT, emails.summary_body(rows), "summary")
    c["status"] = "done"
    c["finished_at"] = iso(at)
    _event(c, at, "all invitations dealt with; summary sent to " + ", ".join(c["managers"]))


# ---------------------------------------------------------------- sandbox helpers
def advance_clock(cid: str, minutes: int) -> dict:
    c = load(cid)
    if c is None:
        return {"ok": False, "errors": ["campaign not found"]}
    if c.get("mode") != "sandbox":
        return {**view(c), "ok": False, "errors": ["The clock can only be moved in sandbox mode."]}
    c["clock_offset_min"] = c.get("clock_offset_min", 0) + max(0, min(int(minutes), 24 * 60))
    save(c)
    return tick(cid)


def tick_all(now: Optional[dt.datetime] = None) -> List[dict]:
    out = []
    for c in list_campaigns():
        if c.get("status") == "running":
            r = tick(c["id"], now=now)
            out.append({"id": c["id"], "status": r.get("status"), "busy": r.get("busy", False)})
    return out


# ---------------------------------------------------------------- what the API / UI return
def view(c: dict) -> dict:
    if c is None:
        return {"ok": False, "errors": ["campaign not found"]}
    invites = []
    for iid in c.get("order", []):
        inv = c["invites"][iid]
        invites.append({k: inv.get(k) for k in ("invite_id", "creator_id", "name", "email", "niche", "campaign",
                                                 "product", "deliverables", "posting_deadline", "manager_email",
                                                 "standard_fee", "max_fee", "on_table", "state", "final_fee", "note",
                                                 "waiting_for", "reminded_count", "countered", "clarified",
                                                 "history", "readings")})
    rejected = c.get("status") == "rejected"
    return {"ok": not rejected, "id": c["id"], "status": c["status"], "mode": c.get("mode"),
            "mirrored": bool(c.get("mirror_to")),
            "file_name": c.get("file_name"), "created_at": c.get("created_at"), "launched_at": c.get("launched_at"),
            "finished_at": c.get("finished_at"), "clock": iso(now_for(c)), "clock_offset_min": c.get("clock_offset_min", 0),
            "errors": c.get("errors", []), "warnings": c.get("warnings", []), "managers": c.get("managers", []),
            "invites": invites, "summary": summary_text(c) if not rejected else "",
            "counts": _counts(c), "events": c.get("events", [])[-200:], "outbox": c.get("outbox", [])[-300:],
            "timers": {"reminder_after_min": config.REMINDER_AFTER_MIN, "give_up_after_min": config.GIVE_UP_AFTER_MIN,
                       "hard_stop_min": config.HARD_STOP_MIN}}


def _counts(c: dict) -> Dict[str, int]:
    out: Dict[str, int] = {}
    for inv in (c.get("invites") or {}).values():
        out[inv["state"]] = out.get(inv["state"], 0) + 1
    return out
