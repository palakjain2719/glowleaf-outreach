"""Every roster layout in scripts/sweep.py must be accepted, and every broken file rejected with the right message."""
import pytest

from glowleaf.roster import parse_roster
from scripts.sweep import BAD, GOOD


@pytest.mark.parametrize("name", list(GOOD))
def test_good_layouts_are_accepted(name):
    r = parse_roster(GOOD[name], name + ".xlsx")
    assert r["ok"], r["errors"]
    assert r["invites"]


@pytest.mark.parametrize("name", list(BAD))
def test_bad_files_are_rejected_clearly(name):
    data, want = BAD[name]
    r = parse_roster(data, name)
    assert not r["ok"]
    assert want.lower() in " ".join(r["errors"]).lower()
