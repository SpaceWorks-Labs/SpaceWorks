"""The due time of a desk handout: computed, capped by an on-site pass, or typed by staff (persona-fx-borrowers F2, F4)."""
from datetime import datetime, timedelta, timezone as tz
from types import SimpleNamespace

import pytest

from apps.hardware_requests import direct_loan_due, guest_lending
from apps.hardware_requests.direct_loan_serializers import DirectLoanIssueSerializer
from apps.hardware_requests.workflow_errors import RequestValidationError
from apps.makerspaces.guest_pass_policy import GuestPassError

NOW = datetime(2026, 12, 26, 9, 0, tzinfo=tz.utc)
CLOSING = NOW + timedelta(hours=9)


@pytest.fixture
def desk(monkeypatch):
    state = {"pass": None}
    space = SimpleNamespace(pk=1, timezone="UTC")
    monkeypatch.setattr(direct_loan_due.timezone, "now", lambda: NOW)
    monkeypatch.setattr(direct_loan_due, "add_local_days", lambda _space, start, days: start + timedelta(days=days))
    monkeypatch.setattr(direct_loan_due, "loan_days", lambda _space, _products: 14)
    monkeypatch.setattr(direct_loan_due, "effective_due", lambda _space, due: due)
    monkeypatch.setattr(guest_lending, "borrowing_pass", lambda *_: state["pass"])
    monkeypatch.setattr(guest_lending, "pass_entitlements", lambda _: SimpleNamespace(on_site_only=True, due_by=CLOSING))
    monkeypatch.setattr(guest_lending, "previous_close", lambda *_: None)
    return state, space


def test_the_loan_period_gives_the_due_time_and_an_on_site_pass_ends_it_with_the_visit(desk):
    state, space = desk
    assert direct_loan_due.handout_due(space, object(), ()) == NOW + timedelta(days=14)
    state["pass"] = SimpleNamespace(valid_until=CLOSING, valid_from=NOW)
    assert direct_loan_due.handout_due(space, object(), ()) == CLOSING


def test_a_typed_due_time_is_kept_as_given(desk):
    due = NOW + timedelta(days=3, minutes=7)
    assert direct_loan_due.handout_due(desk[1], object(), (), due) == due


@pytest.mark.parametrize("due,code", [(NOW, "due_in_past"), (NOW - timedelta(days=1), "due_in_past"),
                                      (NOW + timedelta(days=365, minutes=1), "due_too_late")])
def test_a_typed_due_time_in_the_past_or_beyond_the_maximum_is_refused(desk, due, code):
    with pytest.raises(RequestValidationError) as refused:
        direct_loan_due.handout_due(desk[1], object(), (), due)
    assert refused.value.code == code


def test_a_typed_due_time_after_an_on_site_pass_is_refused_not_cut(desk):
    state, space = desk
    state["pass"] = SimpleNamespace(valid_until=CLOSING, valid_from=NOW)
    with pytest.raises(GuestPassError) as refused:
        direct_loan_due.handout_due(space, object(), (), CLOSING + timedelta(hours=1))
    assert refused.value.detail["code"] == "guest_pass_on_site_only"


def test_the_handout_accepts_an_optional_due_time():
    body = {"borrower_id": 1, "evidence_id": 2, "items": [{"product_id": 3, "quantity": 1}]}
    plain, typed = DirectLoanIssueSerializer(data=body), DirectLoanIssueSerializer(data={**body, "due_at": "2027-01-02T10:00:00Z"})
    assert plain.is_valid() and "due_at" not in plain.validated_data
    assert typed.is_valid() and typed.validated_data["due_at"] == datetime(2027, 1, 2, 10, tzinfo=tz.utc)
