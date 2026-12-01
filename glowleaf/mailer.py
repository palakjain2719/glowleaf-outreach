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
