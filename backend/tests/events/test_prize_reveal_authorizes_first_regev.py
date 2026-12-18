"""REGRESS-EVT (decision 1169, coordinator rule 243): `prize_claims.reveal` authorizes before it validates.

Driven at the service seam, because the HTTP view refuses a browser caller without a recent re-auth before it ever
reaches `reveal`; a route-level comparison would pass whether or not `reveal` itself orders authorization first.
A manager of another space (no money standing here) must be refused with 404 even when the body is invalid. Before the
fix `reveal` validated `RevealInput` first, so the invalid body answered a 400 validation error.
"""
import pytest
from django.http import Http404
from rest_framework.exceptions import ValidationError

from apps.events.judging import prize_access, prize_claims
from tests.events.route_helpers_cx11a_a2 import command
from tests.events.test_prize_switch_session_order_cx11a import encrypted_pii, prize_world  # noqa: F401

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_events]


def _world(encrypted_pii):  # noqa: F811
    from django.contrib.auth import get_user_model
    _space, _client, _foreign, rows = prize_world(False, encrypted_pii)
    # Browser mode hands back a bearer client (no forced user), so take the foreign manager by name.
    actor = get_user_model().objects.get(username="cx11a-foreign-manager")
    return actor, rows["event"].pk, rows["claim"].share_id


def test_reveal_refuses_a_caller_without_money_standing_before_reading_the_body(encrypted_pii):  # noqa: F811
    actor, event_id, share_id = _world(encrypted_pii)
    for body in (command(1, reason_code="pay_winner"), command(1), {}):  # valid, missing field, empty
        with pytest.raises(Http404):
            prize_claims.reveal(event_id, share_id, actor=actor, data=body)


def test_twin_without_the_pre_authorization_the_invalid_body_answers_a_validation_error(encrypted_pii, monkeypatch):  # noqa: F811
    """Stubbed twin: no-op the new check and the old validate-first behaviour returns, so the test above bites."""
    actor, event_id, share_id = _world(encrypted_pii)
    monkeypatch.setattr(prize_access, "event_for_money", lambda actor, event_id: None)
    with pytest.raises(ValidationError):
        prize_claims.reveal(event_id, share_id, actor=actor, data=command(1))
