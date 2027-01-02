"""A hidden payout or private-answer row answers exactly like a missing one: same status, same body."""
from types import SimpleNamespace

import pytest
from django.http import Http404
from rest_framework.exceptions import NotFound

from apps.hardware_requests.exceptions import workflow_exception_handler
from apps.payments.event_payouts import authority
from apps.payments.event_payouts.errors import PayoutError
from apps.payments.event_payouts.http import PrivateView


def _answer(exc):
    response = workflow_exception_handler(exc, {})
    return response.status_code, list(response.data.items())


MISSING = _answer(Http404("No Booking matches the given query."))


@pytest.mark.parametrize("hidden", ["unservable", "other_origin", "not_the_owner", "no_standing"])
def test_authorize_hides_a_row_like_a_missing_one(hidden, monkeypatch):
    actor = SimpleNamespace(pk=1)
    monkeypatch.setattr(authority, "require_payout_session", lambda _request: actor)
    monkeypatch.setattr(authority, "is_servable", lambda _space: hidden != "unservable")
    monkeypatch.setattr(authority, "origin_scoped_makerspace_id", lambda _request: 8 if hidden == "other_origin" else None)
    monkeypatch.setattr(authority, "require_member_account", lambda _actor: None)
    monkeypatch.setattr("apps.accounts.tenant_refusal.has_staff_standing", lambda *_args: False)

    with pytest.raises(NotFound) as refused:
        authority.authorize(object(), SimpleNamespace(pk=7), owner=hidden == "not_the_owner", owner_id=2)

    assert _answer(refused.value) == MISSING


def test_a_payout_view_answers_its_own_not_found_like_a_missing_lookup():
    view = PrivateView()
    view.request, view.args, view.kwargs, view.headers = SimpleNamespace(), (), {}, {}
    view.get_exception_handler = lambda: workflow_exception_handler
    view.get_exception_handler_context = lambda: {}

    response = view.handle_exception(PayoutError("not_found", status=404))

    assert (response.status_code, list(response.data.items())) == MISSING
