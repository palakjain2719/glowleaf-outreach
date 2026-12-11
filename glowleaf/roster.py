"""Read and check the roster workbook. Nothing goes to creators unless this returns no errors.

Two sheets: Creators (creator_id, name, email, niche, standard_fee, max_fee) and Invitations
(invite_id, creator, campaign, product, deliverables, posting deadline, manager email). Headers are matched
loosely (case, spaces, common synonyms) so a renamed column still lines up, but a missing one is an error.
"""
from __future__ import annotations

import datetime as dt
import io
import re
from typing import Dict, List, Optional, Tuple

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")

CREATOR_COLS = {
    "creator_id": ["creator_id", "creatorid", "id", "creator_code"],
    "name": ["name", "creator_name", "full_name"],
    "email": ["email", "creator_email", "email_id", "email_address", "e_mail"],
    "niche": ["niche", "category", "vertical"],
    "standard_fee": ["standard_fee", "standard_fee_inr", "fee", "std_fee", "standard_rate", "base_fee"],
    "max_fee": ["max_fee", "max_fee_inr", "maximum_fee", "max_approved_fee", "approved_max_fee", "max_rate",
                "approved_max", "maximum_approved_fee"],
}
INVITE_COLS = {
    "invite_id": ["invite_id", "inviteid", "invitation_id", "inv_id", "invite"],
    "creator": ["creator_id", "creator", "creator_name"],
    "campaign": ["campaign", "campaign_name", "campaign_id"],
    "product": ["product", "product_name"],
    "deliverables": ["deliverables", "deliverable", "expected_deliverables", "what_to_deliver", "brief",
                     "deliverable_s", "expected_deliverable"],
    "posting_deadline": ["posting_deadline", "deadline", "post_by", "post_by_date", "due_date", "posting_date",
                         "go_live_date"],
    "manager_email": ["manager_email", "brand_manager_email", "report_to", "report_to_email", "manager",
                      "reporting_email", "bm_email", "brand_manager"],
}
OPTIONAL = {"niche", "product"}   # no product column: the campaign name stands in (warning, not an error)


def _norm(h) -> str:
    return re.sub(r"[^a-z0-9]+", "_", str(h or "").strip().lower()).strip("_")


def _clean(v) -> str:
    if v is None:
        return ""
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    return str(v).strip()


def parse_fee(v) -> Optional[int]:
    if v is None or v == "":
        return None
    if isinstance(v, (int, float)):
        return int(round(v)) if v == v else None
    s = str(v).strip().lower().replace(",", "").replace("₹", "").replace("rs.", "").replace("rs", "").replace("inr", "")
    s = s.strip()
    m = re.fullmatch(r"(\d+(?:\.\d+)?)\s*(k|l|lakh|lakhs)?", s)
    if not m:
        return None
    n = float(m.group(1))
    mult = {"k": 1000, "l": 100000, "lakh": 100000, "lakhs": 100000}.get(m.group(2) or "", 1)
    return int(round(n * mult))


def fmt_deadline(v) -> str:
    if isinstance(v, dt.datetime):
        v = v.date()
    if isinstance(v, dt.date):
        return v.strftime("%d %b %Y")
    return _clean(v)


def _map_headers(headers: List, wanted: Dict[str, List[str]]) -> Tuple[Dict[str, int], List[str]]:
    normed = [_norm(h) for h in headers]
    found, missing = {}, []
    for field, aliases in wanted.items():
        idx = next((normed.index(a) for a in aliases if a in normed), None)
        if idx is None:   # looser: an alias contained in the header ("Standard fee (INR)")
            idx = next((i for i, h in enumerate(normed) for a in aliases if len(a) > 3 and h and a in h), None)
        if idx is None:
            if field not in OPTIONAL:
                missing.append(field)
        else:
            found[field] = idx
    return found, missing


def _header_score(row, wanted: Optional[Dict[str, List[str]]]) -> int:
    if not wanted:
        return 0
    normed = [_norm(c) for c in row if _clean(c)]
    return sum(1 for aliases in wanted.values() if any(a in normed for a in aliases))


def _rows(ws, wanted: Optional[Dict[str, List[str]]] = None) -> Tuple[List, List[Tuple[int, List]]]:
    """Header row = the row (among the first 15 non-empty ones) that matches the most expected column names, so a
    title line above the table is skipped. Returns (headers, [(excel_row_number, values)]) skipping blank rows."""
    rows = list(ws.iter_rows(values_only=True))
    filled = [i for i, r in enumerate(rows) if any(_clean(c) for c in r)]
    if not filled:
        return [], []
    start = filled[0]
    best = max(filled[:15], key=lambda i: (_header_score(rows[i], wanted), -i))
    if _header_score(rows[best], wanted) >= 2:
        start = best
    headers = list(rows[start])
    body = [(start + 2 + i, list(r)) for i, r in enumerate(rows[start + 1:]) if any(_clean(c) for c in r)]
    return headers, body


def _pick_sheet(wb, words: List[str], must_have: List[str]):
    for ws in wb.worksheets:
        if any(w in ws.title.lower() for w in words):
            return ws
    for ws in wb.worksheets:   # fall back to recognising the sheet by its headers
        headers, _ = _rows(ws, CREATOR_COLS if "creator" in words else INVITE_COLS)
        normed = {_norm(h) for h in headers}
        if all(any(a in normed for a in alts) for alts in must_have):
            return ws
    return None


def parse_roster(data: bytes, filename: str = "") -> dict:
    """Returns {"ok", "errors", "warnings", "creators", "invites"}; invites already carry their creator's fields."""
    errors: List[str] = []
    warnings: List[str] = []
    out = {"ok": False, "errors": errors, "warnings": warnings, "creators": {}, "invites": []}
    if not data:
        errors.append("The file is empty.")
        return out
    try:
        import openpyxl
        wb = openpyxl.load_workbook(io.BytesIO(data), data_only=True, read_only=True)
    except Exception:  # noqa: BLE001 - any unreadable file gets the same plain message
        errors.append(f"Could not read {filename or 'the file'} as an Excel workbook (.xlsx). "
                      "Upload the roster in the Glowleaf template format.")
        return out

    cws = _pick_sheet(wb, ["creator", "roster"], [["creator_id", "id"], ["standard_fee", "fee"], ["max_fee", "maximum_fee"]])
    iws = _pick_sheet(wb, ["invit", "invite"], [["invite_id", "invitation_id", "inv_id"]])
    if cws is iws:
        iws = None if cws is not None and "invit" not in cws.title.lower() else iws
        cws = None if iws is not None else cws
    if cws is None:
        errors.append("The Creators sheet is missing (expected a sheet listing creator_id, name, email, niche, "
                      "standard_fee, max_fee).")
    if iws is None:
        errors.append("The Invitations sheet is missing (expected a sheet listing invite_id, creator, campaign, "
                      "product, deliverables, posting deadline, manager email).")
    if errors:
        return out

    # ------------------------------------------------------------ creators
    c_headers, c_rows = _rows(cws, CREATOR_COLS)
    c_idx, c_missing = _map_headers(c_headers, CREATOR_COLS)
    if c_missing:
        errors.append(f"Creators sheet: missing column(s) {', '.join(c_missing)}.")
    i_headers, i_rows = _rows(iws, INVITE_COLS)
    i_idx, i_missing = _map_headers(i_headers, INVITE_COLS)
    if i_missing:
        errors.append(f"Invitations sheet: missing column(s) {', '.join(i_missing)}.")
    if "product" not in i_idx:
        warnings.append("Invitations sheet has no product column, so the campaign name is used as the product.")
    if errors:
        return out
    if not c_rows:
        errors.append("Creators sheet has no creators.")
    if not i_rows:
        errors.append("Invitations sheet has no invitations.")

    creators: Dict[str, dict] = {}
    by_name: Dict[str, List[str]] = {}
    for rn, r in c_rows:
        get = lambda f: r[c_idx[f]] if f in c_idx and c_idx[f] < len(r) else None  # noqa: E731
        cid = _clean(get("creator_id"))
        where = f"Creators row {rn}" + (f" ({cid})" if cid else "")
        if not cid:
            errors.append(f"{where}: creator_id is blank.")
            continue
        if cid.upper() in creators:
            errors.append(f"{where}: creator_id {cid} appears more than once.")
            continue
        email = _clean(get("email")).lower()
        name = _clean(get("name"))
        std, mx = parse_fee(get("standard_fee")), parse_fee(get("max_fee"))
        if not email:
            errors.append(f"{where}: {name or 'this creator'} has no email address.")
        elif not EMAIL_RE.match(email):
            errors.append(f"{where}: '{email}' is not a valid email address.")
        if not name:
            errors.append(f"{where}: name is blank.")
        if std is None or std <= 0:
            errors.append(f"{where}: standard_fee '{_clean(get('standard_fee'))}' is not a positive number.")
        if mx is None or mx <= 0:
            errors.append(f"{where}: max_fee '{_clean(get('max_fee'))}' is not a positive number.")
        if std and mx and std > mx:
            errors.append(f"{where}: standard_fee {std} is higher than max_fee {mx}.")
        creators[cid.upper()] = {"creator_id": cid, "name": name, "email": email, "niche": _clean(get("niche")),
                                 "standard_fee": std, "max_fee": mx}
        by_name.setdefault(name.lower(), []).append(cid.upper())

    # ------------------------------------------------------------ invitations
    invites, seen_ids, seen_creators = [], set(), {}
    for rn, r in i_rows:
        get = lambda f: r[i_idx[f]] if f in i_idx and i_idx[f] < len(r) else None  # noqa: E731
        iid = _clean(get("invite_id")).upper().replace(" ", "")
        where = f"Invitations row {rn}" + (f" ({iid})" if iid else "")
        if not iid:
            errors.append(f"{where}: invite_id is blank.")
            continue
        if iid in seen_ids:
            errors.append(f"{where}: invite_id {iid} appears more than once.")
            continue
        seen_ids.add(iid)
        ref = _clean(get("creator"))
        creator = creators.get(ref.upper())
        if creator is None and ref.lower() in by_name and len(by_name[ref.lower()]) == 1:
            creator = creators[by_name[ref.lower()][0]]
        if not ref:
            errors.append(f"{where}: no creator given.")
        elif creator is None:
            errors.append(f"{where}: creator '{ref}' is not on the Creators sheet.")
        elif creator["creator_id"].upper() in seen_creators:
            errors.append(f"{where}: {creator['name']} ({creator['creator_id']}) is already invited in "
                          f"{seen_creators[creator['creator_id'].upper()]}.")
        mgr = _clean(get("manager_email")).lower()
        if not mgr:
            errors.append(f"{where}: no manager email.")
        elif not EMAIL_RE.match(mgr):
            errors.append(f"{where}: manager email '{mgr}' is not a valid email address.")
        fields = {f: _clean(get(f)) for f in ("campaign", "product", "deliverables")}
        if "product" not in i_idx:
            fields["product"] = fields["campaign"]
        for f, v in fields.items():
            if not v:
                errors.append(f"{where}: {f} is blank.")
        raw_deadline = get("posting_deadline")
        deadline = fmt_deadline(raw_deadline)
        if not deadline:
            errors.append(f"{where}: posting deadline is blank.")
        elif isinstance(raw_deadline, (dt.date, dt.datetime)):
            d = raw_deadline.date() if isinstance(raw_deadline, dt.datetime) else raw_deadline
            if d < dt.date.today():
                warnings.append(f"{where}: posting deadline {deadline} is already in the past.")
        if creator is None:
            continue
        seen_creators[creator["creator_id"].upper()] = iid
        invites.append({"invite_id": iid, **creator, **fields, "posting_deadline": deadline, "manager_email": mgr})

    out["creators"] = creators
    out["invites"] = invites
    out["ok"] = not errors
    return out
