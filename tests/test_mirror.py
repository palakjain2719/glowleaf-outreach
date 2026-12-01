"""Resend inbox copies: only for the operator, only in sandbox, never blocking the run."""
from fastapi.testclient import TestClient

from api.index import app
from glowleaf import engine
from glowleaf.mailer import MirrorMailer
from glowleaf.samples import build_workbook

XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


class FakeHTTP:
    def __init__(self, code=200):
        self.code, self.calls = code, []

    def post(self, url, **kw):
        self.calls.append(kw["json"])
        return type("R", (), {"status_code": self.code, "text": "x"})()


def test_mirror_sends_copy_to_inbox_with_original_subject(monkeypatch):
    monkeypatch.setenv("RESEND_API_KEY", "re_test")
    monkeypatch.setattr("time.sleep", lambda s: None)
    http = FakeHTTP()
    m = MirrorMailer("me@example.org", http=http)
    m.send("riya@example.com", "[INV-001] Offer", "Hi Riya")
    sent = http.calls[0]
    assert sent["to"] == ["me@example.org"] and sent["subject"] == "[INV-001] Offer"
    assert "meant for riya@example.com" in sent["text"]


def test_mirror_failure_never_blocks(monkeypatch):
    monkeypatch.setenv("RESEND_API_KEY", "re_test")
    monkeypatch.setattr("time.sleep", lambda s: None)
    m = MirrorMailer("me@example.org", http=FakeHTTP(code=403))
    assert m.send("a@b.co", "[INV-001] x", "y")["id"]
    assert m.errors


def test_only_operator_can_turn_on_inbox_copies(monkeypatch):
    monkeypatch.setenv("OPERATOR_KEY", "k")
    monkeypatch.setenv("RESEND_API_KEY", "re_test")
    monkeypatch.setenv("DEMO_INBOX", "me@example.org")
    c = TestClient(app)
    f = {"file": ("r.xlsx", build_workbook(), XLSX)}
    assert c.post("/api/upload", files=f, data={"mirror": "1"}).json()["mirrored"] is False
    f = {"file": ("r.xlsx", build_workbook(), XLSX)}
    assert c.post("/api/upload", files=f, data={"mirror": "1", "key": "k"}).json()["mirrored"] is True
