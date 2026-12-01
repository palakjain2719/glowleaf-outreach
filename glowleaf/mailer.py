"""Where emails go. Two interchangeable mailers:

* GmailMailer  - live: sends from the connected Gmail account and reads creators' replies from Gmail.
* OutboxMailer - sandbox: nothing leaves the app; every email is kept in the campaign's outbox and replies are
                 typed into the app (or posted to the API). Same engine, same rules, same emails.
"""
from __future__ import annotations

import uuid
from typing import List, Optional


class OutboxMailer:
    live = False

    def send(self, to: str, subject: str, body: str, thread_id: Optional[str] = None,
             reply_to_message_id: Optional[str] = None) -> dict:
        mid = "sbx-" + uuid.uuid4().hex[:12]
        return {"id": mid, "threadId": thread_id or "sbx-thread-" + uuid.uuid4().hex[:8], "message_id": f"<{mid}@sandbox>"}

    def replies(self, inv: dict, since_epoch: int) -> List[dict]:
        return []


class GmailMailer:
    live = True

    def __init__(self, client=None):
        from .google import GoogleClient
        self.client = client or GoogleClient()

    def send(self, to, subject, body, thread_id=None, reply_to_message_id=None) -> dict:
        return self.client.send(to, subject, body, thread_id=thread_id, reply_to_message_id=reply_to_message_id)

    def replies(self, inv: dict, since_epoch: int) -> List[dict]:
        """Messages from the creator about this invitation: in our thread, or in a new thread whose subject has the
        invite ID. Our own sent messages are excluded by id (so testing with your own address still works)."""
        found = {}
        if inv.get("thread_id"):
            for m in self.client.thread(inv["thread_id"]):
                found[m["id"]] = m
        q = f'from:{inv["email"]} "{inv["invite_id"]}" after:{since_epoch}'
        for m in self.client.search(q):
            found.setdefault(m["id"], m)
        ours = set(inv.get("sent_ids") or [])
        out = [m for m in found.values() if m["from"] == inv["email"].lower() and m["id"] not in ours]
        return sorted(out, key=lambda m: m["at"])


class MirrorMailer(OutboxMailer):
    """Sandbox, plus a real copy of every email to one inbox through Resend (for demos and checks).

    Resend without a verified domain can only deliver to the account owner's own address, from
    onboarding@resend.dev, and cannot receive replies. So creators never get these; the operator does,
    with a line saying who the email was meant for. Replies are still typed into the app.
    """
    live = False

    def __init__(self, inbox: str, http=None):
        import requests
        from . import config
        self.inbox = inbox
        self.http = http or requests
        self.key = config.secret("RESEND_API_KEY")
        self.sender = config.secret("RESEND_FROM") or f"{config.BRAND} <onboarding@resend.dev>"
        self.errors: list = []

    def send(self, to, subject, body, thread_id=None, reply_to_message_id=None) -> dict:
        import time
        res = super().send(to, subject, body, thread_id, reply_to_message_id)
        try:
            r = self.http.post("https://api.resend.com/emails", timeout=15,
                               headers={"Authorization": f"Bearer {self.key}", "Content-Type": "application/json"},
                               json={"from": self.sender, "to": [self.inbox], "subject": subject,
                                     "text": f"[Sandbox copy: meant for {to}]\n\n{body}"})
            if r.status_code == 429:          # free plan: 2 emails a second
                time.sleep(1.1)
                r = self.http.post("https://api.resend.com/emails", timeout=15,
                                   headers={"Authorization": f"Bearer {self.key}", "Content-Type": "application/json"},
                                   json={"from": self.sender, "to": [self.inbox], "subject": subject,
                                         "text": f"[Sandbox copy: meant for {to}]\n\n{body}"})
            if r.status_code >= 300:
                self.errors.append(f"Resend {r.status_code}: {r.text[:120]}")
            time.sleep(0.55)
        except Exception as e:  # noqa: BLE001 - the in-app outbox already has it; a failed copy never blocks the run
            self.errors.append(f"Resend: {type(e).__name__}")
        return res
