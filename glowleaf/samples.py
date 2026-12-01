"""Build roster workbooks: the downloadable template, the demo file, and the broken files tests use."""
from __future__ import annotations

import datetime as dt
import io
from typing import List, Optional, Sequence

CREATOR_HEADERS = ["creator_id", "name", "email", "niche", "standard_fee", "max_fee"]
INVITE_HEADERS = ["invite_id", "creator_id", "campaign", "product", "deliverables", "posting_deadline", "manager_email"]

DEMO_CREATORS = [
    ["C001", "Riya Kapoor", "riya.kapoor@example.com", "Skincare", 10000, 14000],
    ["C002", "Arjun Mehta", "arjun.mehta@example.com", "Grooming", 8000, 11000],
    ["C003", "Sana Qureshi", "sana.qureshi@example.com", "Beauty", 12000, 16000],
    ["C004", "Kabir Rao", "kabir.rao@example.com", "Lifestyle", 9000, 12000],
    ["C005", "Meher Shah", "meher.shah@example.com", "Skincare", 7000, 9500],
    ["C006", "Tara Iyer", "tara.iyer@example.com", "Wellness", 11000, 15000],
]


def demo_invites(manager: str = "manager@example.com", deadline: Optional[dt.date] = None,
                 creators: Sequence[Sequence] = DEMO_CREATORS) -> List[list]:
    deadline = deadline or (dt.date.today() + dt.timedelta(days=14))
    return [[f"INV-{i + 1:03d}", c[0], "Glow Serum Launch", "Vitamin C Glow Serum", "1 Reel + 2 Stories",
             deadline, manager] for i, c in enumerate(creators)]


def build_workbook(creators: Optional[Sequence[Sequence]] = None, invites: Optional[Sequence[Sequence]] = None,
                   sheets: Sequence[str] = ("Creators", "Invitations"),
                   creator_headers: Sequence[str] = CREATOR_HEADERS,
                   invite_headers: Sequence[str] = INVITE_HEADERS) -> bytes:
    import openpyxl
    from openpyxl.styles import Font, PatternFill
    creators = DEMO_CREATORS if creators is None else creators
    invites = demo_invites() if invites is None else invites
    wb = openpyxl.Workbook()
    wb.remove(wb.active)
    for name, headers, rows in (("Creators", creator_headers, creators), ("Invitations", invite_headers, invites)):
        if name not in sheets:
            continue
        ws = wb.create_sheet(name)
        ws.append(list(headers))
        for cell in ws[1]:
            cell.font = Font(bold=True, color="FFFFFF")
            cell.fill = PatternFill("solid", fgColor="1F4D3A")
        for r in rows:
            ws.append(list(r))
        for col in ws.columns:
            ws.column_dimensions[col[0].column_letter].width = 22
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
