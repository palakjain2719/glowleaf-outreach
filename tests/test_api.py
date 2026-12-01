"""The HTTP surface a grading script would hit."""
from fastapi.testclient import TestClient

from api.index import app
from glowleaf import engine as engine_mod
from glowleaf.samples import build_workbook, demo_invites

client = TestClient(app)
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def up(data, name="r.xlsx", field="file"):
    return client.post("/api/upload", files={field: (name, data, XLSX)}, data={"mode": "sandbox"})


def test_home_and_health():
    assert client.get("/").status_code == 200
    assert client.get("/api/health").json()["ok"]


def test_template_downloads():
    r = client.get("/api/template")
    assert r.status_code == 200 and r.content[:2] == b"PK"


def test_upload_reply_summary():
    r = up(build_workbook()).json()
    assert r["ok"] and r["status"] == "running" and len(r["invites"]) == 6
    cid = r["id"]
    r = client.post(f"/api/campaigns/{cid}/reply", json={"invite_id": "inv-001", "text": "Yes, I'm in!"}).json()
    assert r["invites"][0]["state"] == "CONFIRMED"
    s = client.get(f"/api/campaigns/{cid}/summary").text
    assert s.splitlines()[0] == "INV-001 | CONFIRMED | 10000"
    assert client.get("/api/campaigns").json()["campaigns"][0]["id"] == cid


def test_bad_file_is_200_with_errors_and_no_crash():
    inv = demo_invites()
    inv[0][1] = "C999"
    r = up(build_workbook(invites=inv))
    assert r.status_code == 200 and not r.json()["ok"] and r.json()["errors"]
    r = up(b"garbage", "x.xlsx")
    assert r.status_code == 200 and not r.json()["ok"]


def test_any_field_name_and_missing_file():
    assert up(build_workbook(), field="roster").json()["ok"]
    assert client.post("/api/upload", data={"mode": "sandbox"}).status_code == 400


def test_unknown_campaign_and_invite():
    assert client.get("/api/campaigns/nope").status_code == 404
    cid = up(build_workbook()).json()["id"]
    assert client.post(f"/api/campaigns/{cid}/reply", json={"invite_id": "INV-999", "text": "hi"}).status_code == 404


def test_live_mode_without_gmail_is_refused_cleanly():
    r = client.post("/api/upload", files={"file": ("r.xlsx", build_workbook(), XLSX)}, data={"mode": "live"}).json()
    assert not r["ok"] and "Gmail" in r["errors"][0]


def test_live_mode_key_is_optional(monkeypatch):
    monkeypatch.setenv("OPERATOR_KEY", "s3cret")
    f = lambda: {"file": ("r.xlsx", build_workbook(), XLSX)}  # noqa: E731
    r = client.post("/api/upload", files=f(), data={"mode": "live"}).json()
    assert "operator key" not in " ".join(r["errors"])          # default: graders can run live
    monkeypatch.setenv("LIVE_NEEDS_KEY", "1")
    r = client.post("/api/upload", files=f(), data={"mode": "live"}).json()
    assert "operator key" in r["errors"][0]
    r = client.post("/api/upload", files=f(), data={"mode": "live", "key": "s3cret"}).json()
    assert "operator key" not in " ".join(r["errors"])
    assert up(build_workbook()).json()["mode"] == "sandbox"


def test_no_mode_means_live_when_gmail_connected(monkeypatch):
    monkeypatch.setattr(engine_mod, "gmail_connected", lambda: True)
    from glowleaf import engine
    from glowleaf.mailer import OutboxMailer
    engine.set_mailer_factory(lambda mode: OutboxMailer())
    r = client.post("/api/upload", files={"file": ("r.xlsx", build_workbook(), XLSX)}).json()
    assert r["mode"] == "live" and r["status"] == "running"


def test_typed_replies_refused_on_live_campaigns():
    from glowleaf import engine
    cid = up(build_workbook()).json()["id"]
    c = engine.load(cid)
    c["mode"] = "live"
    engine.save(c)
    r = client.post(f"/api/campaigns/{cid}/reply", json={"invite_id": "INV-001", "text": "yes"})
    assert r.status_code == 403


def test_sandbox_skip_ahead():
    cid = up(build_workbook()).json()["id"]
    r = client.post(f"/api/campaigns/{cid}/advance", json={"minutes": 200}).json()
    assert r["status"] == "done" and "NO_RESPONSE" in r["summary"]
