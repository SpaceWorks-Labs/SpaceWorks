"""Follow-up 19 (aud-privacy): every way a staff list names a person is hidden from a superadmin without an open
personal-data window, and a search does not confirm what the list hides (no database)."""

from types import SimpleNamespace

import pytest

from apps.accounts.platform_tenant_pii import MASK, _Masker
from apps.admin_api import machine_service_list_filters as filters


def masked(row, *, window=False):
    masker = _Masker(viewer=None, targets=frozenset({7}))
    masker.visible = lambda space: window
    masker.walk(row, masker.default)
    return row


def test_a_machine_job_hides_its_requester_and_collector():
    row = {"title": "Bracket", "requester_name": "Ada", "collected_by_name": "Ben", "member_note": "For Ada",
           "requester": {"id": 3, "username": "ada", "display": "Ada Lovelace"},
           "machine": {"id": 1, "name": "Prusa", "status": "idle"}}
    seen = masked(dict(row, requester=dict(row["requester"])))
    assert seen["requester_name"] == seen["collected_by_name"] == seen["member_note"] == MASK
    assert seen["requester"] == {"id": 3, "username": "ada", "display": MASK}
    assert (seen["title"], seen["machine"]["name"]) == ("Bracket", "Prusa")
    assert masked(dict(row), window=True) == row


@pytest.mark.parametrize("key", [
    "user_name", "holder_name", "guest_name", "payer_name", "reporter_name", "involved_name", "donor_name",
    "buyer_name", "buyer_email", "attendee_email", "guardian_name", "guardian_email", "guardian_phone",
    "dependent_name", "claimed_by_name", "claim_note", "requester_display", "borrower_display"])
def test_a_list_row_hides_the_person_under_each_name(key):
    assert masked({"id": 1, key: "Ada"})[key] == MASK


def test_a_sponsoring_company_keeps_its_name_and_a_sponsoring_member_does_not():
    assert masked({"id": 1, "sponsor_name": "Acme"})["sponsor_name"] == "Acme"
    assert masked({"id": 1, "holder_name": "Ada", "sponsor_name": "Ben"})["sponsor_name"] == MASK


@pytest.mark.parametrize("window", [True, False])
def test_a_job_search_by_name_needs_the_same_window(monkeypatch, window):
    seen = []
    monkeypatch.setattr(filters, "pii_visible", lambda viewer, space: window)
    monkeypatch.setattr(filters, "_requester_name_match",
                        lambda rows, term, space, request: seen.append("name") or filters.Q())
    rows = SimpleNamespace(annotate=lambda **kwargs: seen.append("full name") or rows,
                           filter=lambda match: str(match))
    found = filters._search(rows, "ada", 7, SimpleNamespace(user=None))
    assert ("requester_full_name_search" in found) is window
    assert seen == (["full name", "name"] if window else [])
    assert "title__icontains" in found and "requester__username__icontains" in found
