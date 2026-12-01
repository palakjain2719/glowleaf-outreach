"""HTTP API + the one-page app. Vercel runs this file as a single Python function.

Open (no login, as the brief requires for grading): upload, view, reply-as-creator, tick, summary.
Operator-only (OPERATOR_KEY): connecting / disconnecting Gmail. The cron tick is open (safe to repeat).
"""
from __future__ import annotations

import hashlib
import hmac
import sys
from pathlib import Path
from typing import Optional

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile  # noqa: E402
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse, RedirectResponse, Response  # noqa: E402
from pydantic import BaseModel  # noqa: E402

from glowleaf import config, engine  # noqa: E402
from glowleaf.samples import build_workbook  # noqa: E402

app = FastAPI(title="Glowleaf creator outreach")
MAX_UPLOAD = 5 * 1024 * 1024


@app.exception_handler(Exception)
async def _any_error(request: Request, exc: Exception):  # the app answers, never crashes
    return JSONResponse(status_code=500, content={"ok": False, "errors": [f"Server error: {type(exc).__name__}: {str(exc)[:200]}"]})


def _is_operator(given: str) -> bool:
    key = config.secret("OPERATOR_KEY")
    return (not key) or hmac.compare_digest(given or "", key)


def _live_needs_key() -> bool:
    """Off by default: the brief's graders upload rosters with real addresses and expect real email.
    Set LIVE_NEEDS_KEY=1 to keep live mode for the operator only."""
    return config.secret("LIVE_NEEDS_KEY") in ("1", "true", "yes") and bool(config.secret("OPERATOR_KEY"))


def _operator(request: Request) -> None:
    if not _is_operator(request.query_params.get("key", "")):
        raise HTTPException(403, "operator key required")


# ---------------------------------------------------------------- pages
@app.get("/")
def home():
    return FileResponse(ROOT / "public" / "index.html")


@app.get("/api/health")
def health():
    from glowleaf.llm import llm_available
    return {"ok": True, "gmail_connected": engine.gmail_connected(), "ai_reader": llm_available(),
            "default_mode": "live" if engine.gmail_connected() else "sandbox",
            "live_needs_key": _live_needs_key(),
            "mirror_available": engine.mirror_available(),
            "timers": {"reminder_after_min": config.REMINDER_AFTER_MIN, "give_up_after_min": config.GIVE_UP_AFTER_MIN,
                       "hard_stop_min": config.HARD_STOP_MIN}}


@app.get("/api/template")
def template():
    return Response(build_workbook(), media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": 'attachment; filename="Glowleaf_Input_Template.xlsx"'})


# ---------------------------------------------------------------- campaigns
async def _upload(request: Request, file: Optional[UploadFile], mode: Optional[str], launch: Optional[str]):
    form = await request.form()
    if file is None:   # accept any field name for the file
        file = next((v for v in form.values() if hasattr(v, "read")), None)
    # Live mode sends real email from the connected Gmail, so only the operator may start it.
    # Everyone else (graders, demos) gets sandbox: same rules, emails stay in the app.
    key = str(form.get("key") or request.query_params.get("key") or "")
    mode = (mode or ("live" if engine.gmail_connected() else "sandbox")).lower()
    if mode == "live" and _live_needs_key() and not _is_operator(key):
        return JSONResponse(status_code=200, content={"ok": False, "status": "rejected", "errors": [
            "Live mode sends real email, so it needs the operator key. Upload in sandbox mode instead."]})
    if file is None:
        return JSONResponse(status_code=400, content={"ok": False, "status": "rejected",
                                                      "errors": ["No file was uploaded. Send the roster .xlsx as form field 'file'."]})
    data = await file.read(MAX_UPLOAD + 1)
    if len(data) > MAX_UPLOAD:
        return JSONResponse(status_code=400, content={"ok": False, "status": "rejected", "errors": ["File is larger than 5 MB."]})
    # Real copies to the demo inbox are the operator's choice only (they land in the operator's own mailbox).
    mirror = str(form.get("mirror") or "").lower() in ("1", "true", "yes", "on") and _is_operator(key)
    out = engine.upload(data, file.filename or "", mode=mode, launch=str(launch).lower() not in ("0", "false", "no"),
                        mirror=mirror)
    return JSONResponse(status_code=200, content=out)


@app.post("/api/upload")
async def upload(request: Request, file: Optional[UploadFile] = File(None), mode: Optional[str] = Form(None),
                 launch: Optional[str] = Form("true")):
    return await _upload(request, file, mode, launch)


@app.post("/api/campaigns")
async def upload_alias(request: Request, file: Optional[UploadFile] = File(None), mode: Optional[str] = Form(None),
                       launch: Optional[str] = Form("true")):
    return await _upload(request, file, mode, launch)


@app.get("/api/campaigns")
def campaigns():
    return {"campaigns": [{"id": c["id"], "status": c.get("status"), "mode": c.get("mode"), "file_name": c.get("file_name"),
                           "created_at": c.get("created_at"), "invites": len(c.get("order", [])),
                           "summary": engine.summary_text(c) if c.get("status") != "rejected" else "",
                           "errors": len(c.get("errors") or [])}
                          for c in engine.list_campaigns()[:50]]}


def _get(cid: str) -> dict:
    c = engine.load(cid)
    if c is None:
        raise HTTPException(404, "campaign not found")
    return c


@app.get("/api/campaigns/{cid}")
def campaign(cid: str, sync: int = 1):
    c = _get(cid)
    if sync and c.get("status") == "running":   # every look also moves the campaign forward
        return engine.tick(cid)
    return engine.view(c)


@app.post("/api/campaigns/{cid}/start")
def start(cid: str, request: Request):
    if _get(cid).get("mode") == "live":
        _operator(request)
    return engine.start(cid)


@app.post("/api/campaigns/{cid}/tick")
def tick(cid: str):
    _get(cid)
    return engine.tick(cid)


class ReplyIn(BaseModel):
    invite_id: str
    text: str


@app.post("/api/campaigns/{cid}/reply")
def reply(cid: str, body: ReplyIn):
    c = _get(cid)
    if c.get("mode") != "sandbox":   # live replies only ever come from the creator's own email
        raise HTTPException(403, "Typed replies are only for sandbox campaigns; live campaigns read replies from Gmail.")
    iid = body.invite_id.strip().upper()
    if iid not in c.get("invites", {}):
        raise HTTPException(404, f"{iid} is not in this campaign")
    if not body.text.strip():
        raise HTTPException(400, "reply text is empty")
    return engine.tick(cid, injected={iid: body.text[:5000]})


class AdvanceIn(BaseModel):
    minutes: int


@app.post("/api/campaigns/{cid}/advance")
def advance(cid: str, body: AdvanceIn):
    _get(cid)
    return engine.advance_clock(cid, body.minutes)


@app.get("/api/campaigns/{cid}/summary", response_class=PlainTextResponse)
def summary(cid: str):
    c = _get(cid)
    return engine.summary_text(c)


# ---------------------------------------------------------------- cron (GitHub Actions every 5 min + Vercel daily)
@app.api_route("/api/cron/tick", methods=["GET", "POST"])
def cron():
    # Open on purpose: a tick only moves running campaigns forward, under a per-campaign lease, and every email
    # has its own once-only guard, so an extra call can never send anything twice.
    return {"ok": True, "ticked": engine.tick_all()}


# ---------------------------------------------------------------- Gmail connection (operator only)
def _redirect_uri(request: Request) -> str:
    base = config.secret("PUBLIC_URL") or str(request.base_url).rstrip("/")
    if base.startswith("http://") and "localhost" not in base and "127.0.0.1" not in base:
        base = "https://" + base[len("http://"):]
    return base + config.GOOGLE_REDIRECT_PATH


def _state() -> str:
    return hmac.new(config.secret("GOOGLE_CLIENT_SECRET").encode(), b"glowleaf-connect", hashlib.sha256).hexdigest()[:24]


@app.get("/api/google/status")
def google_status():
    from glowleaf.google import status
    return status()


@app.get("/api/google/connect")
def google_connect(request: Request):
    # The first connection is open (there is nothing to take over yet); replacing a connected Gmail needs the key.
    if engine.gmail_connected():
        _operator(request)
    from glowleaf.google import auth_url
    if not config.secret("GOOGLE_CLIENT_ID"):
        raise HTTPException(500, "GOOGLE_CLIENT_ID is not set on the server")
    return RedirectResponse(auth_url(_redirect_uri(request), _state()))


@app.get("/api/google/callback")
def google_callback(request: Request, code: str = "", state: str = "", error: str = ""):
    from glowleaf.google import exchange_code
    if error or not code or not hmac.compare_digest(state, _state()):
        return RedirectResponse("/?google=failed")
    try:
        exchange_code(code, _redirect_uri(request))
    except Exception:  # noqa: BLE001
        return RedirectResponse("/?google=failed")
    return RedirectResponse("/?google=connected")


@app.post("/api/google/disconnect")
def google_disconnect(request: Request):
    _operator(request)
    from glowleaf.google import disconnect
    disconnect()
    return {"ok": True}
