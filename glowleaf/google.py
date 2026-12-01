"""Google: OAuth sign-in and Gmail (send in-thread, read threads, search replies).

Plain REST calls with `requests`. The refresh token lives in the store (Supabase on Vercel), never in code
or logs. Tests replace GoogleClient with a fake.
"""
from __future__ import annotations

import base64
import datetime as dt
import re
import time
import uuid
from email.mime.text import MIMEText
from email.utils import formataddr, parseaddr
from typing import List, Optional
from urllib.parse import urlencode

import requests

from . import config
from .store import get_store

AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
USERINFO_URL = "https://openidconnect.googleapis.com/v1/userinfo"
GMAIL = "https://gmail.googleapis.com/gmail/v1/users/me"
CAL = "https://www.googleapis.com/calendar/v3"


class GoogleNotConnected(RuntimeError):
    pass


def client_id() -> str:
    return config.secret("GOOGLE_CLIENT_ID")


def auth_url(redirect_uri: str, state: str) -> str:
    return AUTH_URL + "?" + urlencode({
        "client_id": client_id(), "redirect_uri": redirect_uri, "response_type": "code",
        "scope": " ".join(config.GOOGLE_SCOPES), "access_type": "offline", "prompt": "consent",
        "include_granted_scopes": "true", "state": state})


def exchange_code(code: str, redirect_uri: str, http=requests) -> dict:
    r = http.post(TOKEN_URL, data={"code": code, "client_id": client_id(), "client_secret": config.secret("GOOGLE_CLIENT_SECRET"),
                                   "redirect_uri": redirect_uri, "grant_type": "authorization_code"}, timeout=20)
    tok = r.json()
    if r.status_code != 200 or "refresh_token" not in tok:
        raise RuntimeError(f"Google sign-in failed: {tok.get('error_description') or tok.get('error') or r.status_code}")
    who = http.get(USERINFO_URL, headers={"Authorization": f"Bearer {tok['access_token']}"}, timeout=20).json()
    saved = {"refresh_token": tok["refresh_token"], "email": who.get("email", ""), "scope": tok.get("scope", ""),
             "connected_at": dt.datetime.now(dt.timezone.utc).isoformat()}
    get_store().put("google", "token", saved)
    return {"email": saved["email"]}


def status() -> dict:
    tok = get_store().get("google", "token") or {}
    return {"configured": bool(client_id() and config.secret("GOOGLE_CLIENT_SECRET")),
            "connected": bool(tok.get("refresh_token")), "email": tok.get("email", "")}


def disconnect() -> None:
    get_store().delete("google", "token")


def _b64url_decode(s: str) -> str:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4)).decode("utf-8", errors="replace")


def _plain_text(payload: dict) -> str:
    """Prefer text/plain; fall back to stripped text/html."""
    parts, stack = [], [payload]
    while stack:
        p = stack.pop(0)
        stack.extend(p.get("parts") or [])
        data = (p.get("body") or {}).get("data")
        if data:
            parts.append((p.get("mimeType", ""), _b64url_decode(data)))
    for mime, text in parts:
        if mime == "text/plain":
            return text
    for mime, text in parts:
        if mime == "text/html":
            return html_to_text(text)
    return ""


QUOTE_HTML = re.compile(r'<(div|blockquote)[^>]*(gmail_quote|gmail_attr|yahoo_quoted|divRplyFwdMsg|moz-cite-prefix)|'
                        r'<blockquote|<hr[^>]*id="?stopSpelling|<div id="?appendonsend', re.I)


def html_to_text(html: str) -> str:
    """Only what the person wrote: cut at the quoted thread (Gmail, Outlook, Apple, Yahoo), keep line breaks."""
    import html as _html
    m = QUOTE_HTML.search(html or "")
    if m:
        html = html[:m.start()]
    html = re.sub(r"(?is)<(script|style)[^>]*>.*?</\1>", " ", html)
    html = re.sub(r"(?i)<br\s*/?>|</(p|div|li|tr)>", "\n", html)
    text = _html.unescape(re.sub(r"<[^>]+>", " ", html))
    return "\n".join(re.sub(r"[ \t]+", " ", ln).strip() for ln in text.splitlines()).strip()


class GoogleClient:
    def __init__(self, http=requests):
        self.http = http
        self._token = None
        self._expiry = 0.0
        tok = get_store().get("google", "token") or {}
        self.refresh_token = tok.get("refresh_token")
        self.email = tok.get("email", "")
        if not self.refresh_token:
            raise GoogleNotConnected("Google is not connected")

    def _access(self) -> str:
        if self._token and time.time() < self._expiry - 60:
            return self._token
        r = self.http.post(TOKEN_URL, data={"client_id": client_id(), "client_secret": config.secret("GOOGLE_CLIENT_SECRET"),
                                            "refresh_token": self.refresh_token, "grant_type": "refresh_token"}, timeout=20)
        j = r.json()
        if r.status_code != 200:
            raise GoogleNotConnected(f"Google token refresh failed: {j.get('error')} - reconnect Google in the app")
        self._token, self._expiry = j["access_token"], time.time() + int(j.get("expires_in", 3600))
        return self._token

    def _call(self, method: str, url: str, **kw):
        r = self.http.request(method, url, headers={"Authorization": f"Bearer {self._access()}"}, timeout=25, **kw)
        if r.status_code >= 300:
            raise RuntimeError(f"Google API {r.status_code}: {r.text[:200]}")
        return r.json() if r.content else {}

    # ---------------------------------------------------------------- Gmail
    def send(self, to: str, subject: str, body: str, thread_id: Optional[str] = None,
             reply_to_message_id: Optional[str] = None) -> dict:
        """Send (optionally inside a thread). Returns {"id", "threadId", "message_id"}."""
        msg = MIMEText(body, "plain", "utf-8")
        msg["To"], msg["From"], msg["Subject"] = to, formataddr((config.BRAND, self.email)), subject
        own_id = f"<{uuid.uuid4().hex}@glowleaf-outreach>"
        msg["Message-ID"] = own_id
        if reply_to_message_id:
            msg["In-Reply-To"] = reply_to_message_id
            msg["References"] = reply_to_message_id
        payload = {"raw": base64.urlsafe_b64encode(msg.as_bytes()).decode()}
        if thread_id:
            payload["threadId"] = thread_id
        out = self._call("POST", f"{GMAIL}/messages/send", json=payload)
        return {"id": out["id"], "threadId": out["threadId"], "message_id": own_id}

    @staticmethod
    def _parse(m: dict) -> dict:
        headers = {h["name"].lower(): h["value"] for h in (m.get("payload") or {}).get("headers", [])}
        return {"id": m["id"], "threadId": m.get("threadId"),
                "at": dt.datetime.fromtimestamp(int(m["internalDate"]) / 1000, dt.timezone.utc),
                "from": parseaddr(headers.get("from", ""))[1].lower(), "subject": headers.get("subject", ""),
                "message_id": headers.get("message-id", ""), "labels": m.get("labelIds", []),
                "text": _plain_text(m.get("payload") or {})}

    def thread(self, thread_id: str) -> List[dict]:
        """Messages oldest-first: {id, threadId, at (datetime), from, subject, message_id, text}."""
        j = self._call("GET", f"{GMAIL}/threads/{thread_id}", params={"format": "full"})
        return [self._parse(m) for m in j.get("messages", [])]

    def search(self, query: str, limit: int = 20) -> List[dict]:
        """Messages matching a Gmail search (e.g. a creator replying in a new thread)."""
        j = self._call("GET", f"{GMAIL}/messages", params={"q": query, "maxResults": limit})
        out = []
        for ref in j.get("messages", []) or []:
            m = self._call("GET", f"{GMAIL}/messages/{ref['id']}", params={"format": "full"})
            out.append(self._parse(m))
        return sorted(out, key=lambda x: x["at"])
