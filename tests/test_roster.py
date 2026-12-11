import datetime as dt

from glowleaf.roster import parse_roster
from glowleaf.samples import DEMO_CREATORS, build_workbook, demo_invites


def ok(**kw):
    return parse_roster(build_workbook(**kw), "t.xlsx")


def test_valid_demo_file():
    r = ok()
    assert r["ok"], r["errors"]
    assert len(r["invites"]) == 6
    inv = r["invites"][0]
    assert inv["invite_id"] == "INV-001" and inv["email"] == "riya.kapoor@example.com"
    assert inv["standard_fee"] == 10000 and inv["max_fee"] == 14000 and inv["product"] == "Vitamin C Glow Serum"


def test_missing_invitations_sheet():
    r = ok(sheets=("Creators",))
    assert not r["ok"] and any("Invitations sheet is missing" in e for e in r["errors"])


def test_missing_creators_sheet():
    r = ok(sheets=("Invitations",))
    assert not r["ok"] and any("Creators sheet is missing" in e for e in r["errors"])


def test_every_planted_error_is_listed():
    creators = [list(c) for c in DEMO_CREATORS[:3]]
    creators[0][4], creators[0][5] = 20000, 14000          # standard above max
    creators[2][2] = None                                  # no email
    inv = demo_invites(creators=creators)
    inv[0][6] = None                                       # no manager email
    inv[1][1] = "C999"                                     # creator not on the list
    r = ok(creators=creators, invites=inv)
    text = "\n".join(r["errors"])
    assert not r["ok"]
    assert "higher than max_fee" in text
    assert "has no email" in text
    assert "no manager email" in text
    assert "'C999' is not on the Creators sheet" in text


def test_uninvited_creator_without_email_still_rejected():
    creators = [list(c) for c in DEMO_CREATORS]
    creators.append(["C099", "No Mail", None, "Skincare", 5000, 6000])
    assert not ok(creators=creators)["ok"]


def test_bad_values():
    creators = [list(c) for c in DEMO_CREATORS[:2]]
    creators[0][5] = "lots"
    creators[1][2] = "not-an-email"
    inv = demo_invites(creators=creators)
    inv[1][6] = "boss@"
    text = "\n".join(ok(creators=creators, invites=inv)["errors"])
    assert "max_fee 'lots'" in text and "'not-an-email' is not a valid" in text and "'boss@'" in text


def test_duplicates_and_blanks():
    inv = demo_invites()
    inv[1][0] = "INV-001"
    inv[2][4] = None
    text = "\n".join(ok(invites=inv)["errors"])
    assert "appears more than once" in text and "deliverables is blank" in text


def test_loose_headers_and_fee_strings():
    creators = [["C001", "Riya", "riya@example.com", "Skincare", "₹10,000", "14k"]]
    inv = [["inv-001", "Riya", "Camp", "Serum", "1 Reel", dt.date.today(), "m@example.com"]]
    r = ok(creators=creators, invites=inv,
           creator_headers=["Creator ID", "Name", "Email", "Niche", "Standard Fee (INR)", "Max Fee (INR)"],
           invite_headers=["Invite ID", "Creator", "Campaign", "Product", "Deliverables", "Posting Deadline",
                           "Manager Email"])
    assert r["ok"], r["errors"]
    assert r["invites"][0]["invite_id"] == "INV-001" and r["invites"][0]["max_fee"] == 14000


def test_not_an_excel_file():
    r = parse_roster(b"hello,world\n1,2", "x.csv")
    assert not r["ok"] and "Excel" in r["errors"][0]


def test_empty_file():
    assert not parse_roster(b"", "x.xlsx")["ok"]


def test_missing_column():
    r = ok(invite_headers=["invite_id", "creator_id", "campaign", "product", "deliverables", "posting_deadline", "x"])
    assert any("manager_email" in e for e in r["errors"])


def test_missing_product_column_uses_campaign_name():
    import io, openpyxl
    from glowleaf.roster import parse_roster
    from glowleaf.samples import build_workbook
    wb = openpyxl.load_workbook(io.BytesIO(build_workbook()))
    ws = wb["Invitations"]
    col = [c.value for c in ws[1]].index("product") + 1
    ws.delete_cols(col)
    buf = io.BytesIO(); wb.save(buf)
    out = parse_roster(buf.getvalue(), "probe.xlsx")
    assert out["ok"], out["errors"]
    assert out["invites"][0]["product"] == out["invites"][0]["campaign"]
    assert any("product" in w for w in out["warnings"])
