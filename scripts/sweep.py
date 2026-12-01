"""Robustness sweep: many roster layouts (should be accepted) and many broken files (should be rejected cleanly).

Runs against the local app by default (throwaway store, sandbox, no email). With --url it hits a deployed app instead,
uploading in sandbox mode, and prints each campaign id so test data can be removed afterwards.
"""
import datetime as dt, io, json, os, sys, tempfile
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import openpyxl

C_H = ["creator_id", "name", "email", "niche", "standard_fee", "max_fee"]
I_H = ["invite_id", "creator_id", "campaign", "product", "deliverables", "posting_deadline", "manager_email"]
CR = [["C001", "Riya Kapoor", "riya@example.com", "Skincare", 10000, 14000],
      ["C002", "Arjun Mehta", "arjun@example.com", "Grooming", 8000, 11000]]
D = dt.date.today() + dt.timedelta(days=14)
IV = [["INV-001", "C001", "Glow Launch", "Vitamin C Serum", "1 Reel + 2 Stories", D, "m@example.com"],
      ["INV-002", "C002", "Glow Launch", "Vitamin C Serum", "1 Reel", D, "m@example.com"]]


def wb(sheets):
    """sheets: list of (title, rows) where rows[0] is the header (or rows start with blank rows)."""
    w = openpyxl.Workbook(); w.remove(w.active)
    for title, rows in sheets:
        ws = w.create_sheet(title)
        for r in rows:
            ws.append(list(r))
    b = io.BytesIO(); w.save(b); return b.getvalue()


def std(c_h=C_H, i_h=I_H, cr=CR, iv=IV, names=("Creators", "Invitations")):
    return wb([(names[0], [c_h] + cr), (names[1], [i_h] + iv)])


GOOD = {
    "template as given": std(),
    "sheets in reverse order": wb([("Invitations", [I_H] + IV), ("Creators", [C_H] + CR)]),
    "sheet names Sheet1/Sheet2": std(names=("Sheet1", "Sheet2")),
    "sheet names lower-case": std(names=("creators", "invitations")),
    "sheet names 'Creator List'/'Campaign Invites'": std(names=("Creator List", "Campaign Invites")),
    "Title Case headers with spaces": std(c_h=["Creator ID", "Name", "Email", "Niche", "Standard Fee", "Max Fee"],
                                           i_h=["Invite ID", "Creator ID", "Campaign", "Product", "Deliverables", "Posting Deadline", "Manager Email"]),
    "headers with units": std(c_h=["creator_id", "name", "email", "niche", "standard_fee (INR)", "max_fee (INR)"]),
    "invite sheet says 'creator' not creator_id": std(i_h=["invite_id", "creator"] + I_H[2:]),
    "invite refers to creator by name": std(iv=[[r[0], c[1]] + r[2:] for r, c in zip(IV, CR)]),
    "headers 'deadline' and 'brand_manager_email'": std(i_h=I_H[:5] + ["deadline", "brand_manager_email"]),
    "extra columns": std(c_h=C_H + ["instagram", "followers"], cr=[r + ["@x", 120000] for r in CR],
                         i_h=I_H + ["notes"], iv=[r + ["priority"] for r in IV]),
    "columns in a different order": wb([("Creators", [[h for h in reversed(C_H)]] + [list(reversed(r)) for r in CR]),
                                        ("Invitations", [I_H] + IV)]),
    "blank rows between data": wb([("Creators", [C_H, CR[0], [None] * 6, CR[1]]), ("Invitations", [I_H, IV[0], [], IV[1]])]),
    "title rows above the header": wb([("Creators", [["Glowleaf creator roster"], [], C_H] + CR), ("Invitations", [I_H] + IV)]),
    "fees as text with ₹ and commas": std(cr=[["C001", "Riya", "riya@example.com", "Skincare", "₹10,000", "₹14,000"],
                                              ["C002", "Arjun", "arjun@example.com", "Grooming", "8000", "11k"]]),
    "fees as floats": std(cr=[r[:4] + [float(r[4]), float(r[5])] for r in CR]),
    "deadline as text": std(iv=[r[:5] + ["2026-12-20"] + r[6:] for r in IV]),
    "deadline as dd/mm/yyyy text": std(iv=[r[:5] + ["20/12/2026"] + r[6:] for r in IV]),
    "deadline as datetime": std(iv=[r[:5] + [dt.datetime(2026, 12, 20, 18, 0)] + r[6:] for r in IV]),
    "lower-case ids and spaces": std(cr=[[" c001 ", "Riya", " Riya@Example.com ", "Skincare", 10000, 14000], CR[1]],
                                     iv=[["inv-001", "C001"] + IV[0][2:], IV[1]]),
    "upper-case emails": std(cr=[r[:2] + [r[2].upper()] + r[3:] for r in CR], iv=[r[:6] + [r[6].upper()] for r in IV]),
    "standard equals max": std(cr=[r[:4] + [10000, 10000] for r in CR]),
    "one creator, one invite": std(cr=CR[:1], iv=IV[:1]),
    "creator on roster but not invited": std(iv=IV[:1]),
    "20 creators": std(cr=[[f"C{i:03d}", f"Creator {i}", f"c{i}@example.com", "Skincare", 5000 + i * 100, 9000 + i * 100] for i in range(1, 21)],
                       iv=[[f"INV-{i:03d}", f"C{i:03d}", "Glow", "Serum", "1 Reel", D, "m@example.com"] for i in range(1, 21)]),
    "two managers": std(iv=[IV[0], IV[1][:6] + ["m2@example.com"]]),
    "invite ids not INV-format": std(iv=[["A1"] + IV[0][1:], ["A2"] + IV[1][1:]]),
    "extra empty third sheet": wb([("Creators", [C_H] + CR), ("Invitations", [I_H] + IV), ("Notes", [])]),
    "niche missing column": std(c_h=["creator_id", "name", "email", "standard_fee", "max_fee"], cr=[r[:3] + r[4:] for r in CR]),
}

BAD = {
    "missing Invitations sheet": (wb([("Creators", [C_H] + CR)]), "Invitations sheet is missing"),
    "missing Creators sheet": (wb([("Invitations", [I_H] + IV)]), "Creators sheet is missing"),
    "creator not on list": (std(iv=[IV[0], ["INV-002", "C999"] + IV[1][2:]]), "not on the Creators sheet"),
    "creator with no email": (std(cr=[CR[0], CR[1][:2] + [None] + CR[1][3:]]), "has no email"),
    "invite with no manager email": (std(iv=[IV[0], IV[1][:6] + [None]]), "no manager email"),
    "bad email format": (std(cr=[CR[0], CR[1][:2] + ["arjun-at-example"] + CR[1][3:]]), "not a valid email"),
    "bad manager email": (std(iv=[IV[0], IV[1][:6] + ["boss@"]]), "not a valid email"),
    "standard above max": (std(cr=[CR[0][:4] + [20000, 14000], CR[1]]), "higher than max_fee"),
    "fee not a number": (std(cr=[CR[0][:4] + ["ten thousand", 14000], CR[1]]), "not a positive number"),
    "negative fee": (std(cr=[CR[0][:4] + [-5, 14000], CR[1]]), "not a positive number"),
    "duplicate invite id": (std(iv=[IV[0], ["INV-001"] + IV[1][1:]]), "more than once"),
    "duplicate creator id": (std(cr=[CR[0], ["C001"] + CR[1][1:]]), "more than once"),
    "creator invited twice": (std(iv=[IV[0], ["INV-002", "C001"] + IV[1][2:]]), "already invited"),
    "empty Invitations sheet": (std(iv=[]), "no invitations"),
    "empty Creators sheet": (std(cr=[]), "no creators"),
    "totally empty sheets": (wb([("Creators", []), ("Invitations", [])]), "missing column"),
    "missing max_fee column": (std(c_h=C_H[:5], cr=[r[:5] for r in CR]), "max_fee"),
    "missing manager column": (std(i_h=I_H[:6], iv=[r[:6] for r in IV]), "manager_email"),
    "blank deliverables": (std(iv=[IV[0], IV[1][:4] + [None] + IV[1][5:]]), "deliverables is blank"),
    "blank deadline": (std(iv=[IV[0], IV[1][:5] + [None] + IV[1][6:]]), "deadline is blank"),
    "csv file": (b"creator_id,name,email\nC001,Riya,riya@example.com\n", "Excel"),
    "png renamed to xlsx": (b"\x89PNG\r\n\x1a\n" + b"0" * 200, "Excel"),
    "empty file": (b"", "empty"),
    "truncated xlsx": (std()[:500], "Excel"),
}


def local(data, name):
    from fastapi.testclient import TestClient
    from api.index import app
    r = TestClient(app).post("/api/upload", files={"file": (name, data, "application/octet-stream")}, data={"mode": "sandbox"})
    return r.status_code, r.json()


def remote(url):
    import requests
    def go(data, name):
        r = requests.post(url.rstrip("/") + "/api/upload", files={"file": (name, data)}, data={"mode": "sandbox"}, timeout=60)
        try:
            return r.status_code, r.json()
        except ValueError:
            return r.status_code, {"ok": False, "errors": [r.text[:200]]}
    return go


if __name__ == "__main__":
    url = sys.argv[sys.argv.index("--url") + 1] if "--url" in sys.argv else None
    if url:
        call = remote(url)
    else:
        for k in ("SUPABASE_URL", "SUPABASE_SERVICE_ROLE_KEY", "GOOGLE_CLIENT_ID", "LLM_API_KEY"):
            os.environ.pop(k, None)
        from glowleaf import config, engine, store
        from glowleaf.mailer import OutboxMailer
        tmp = Path(tempfile.mkdtemp()); config.DATA_DIR = tmp; store.set_store(store.FileStore(tmp))
        engine.set_mailer_factory(lambda m: OutboxMailer()); engine.gmail_connected = lambda: False
        call = local
    fails, ids = 0, []
    print("GOOD files (must be accepted):")
    for name, data in GOOD.items():
        code, j = call(data, name + ".xlsx")
        ok = code == 200 and j.get("ok") and j.get("status") == "running"
        ids.append(j.get("id"))
        fails += not ok
        print(f"  {'PASS' if ok else 'FAIL'}  {name}: {len(j.get('invites') or [])} invite(s)" + ("" if ok else f"  {code} {j.get('errors')}"))
    print("BAD files (must be rejected with the right message, never crash):")
    for name, (data, want) in BAD.items():
        code, j = call(data, name + (".csv" if "csv" in name else ".xlsx"))
        errs = " ".join(j.get("errors") or [])
        ok = code in (200, 400) and not j.get("ok") and want.lower() in errs.lower()
        ids.append(j.get("id"))
        fails += not ok
        print(f"  {'PASS' if ok else 'FAIL'}  {name}" + ("" if ok else f"  {code} want '{want}' got {errs[:160]}"))
    print(f"\n{len(GOOD) + len(BAD) - fails}/{len(GOOD) + len(BAD)} passed")
    if url:
        print("campaign ids created:", json.dumps([i for i in ids if i]))
    sys.exit(1 if fails else 0)
