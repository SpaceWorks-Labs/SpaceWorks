"""line-web-02-r2 F9 (P2-F11): a one-off gift carries an Idempotency-Key and a retry replays it."""

import pytest
from rest_framework.test import APIClient

from apps.payments.donations.models import Donation
from apps.payments.models import Payment
from tests.l18_local.helpers import CODE, client, fixed_code, give_url, setup

pytestmark = pytest.mark.django_db


def _gifts(space):
    return (Donation.objects.filter(makerspace=space).count(),
            Payment.objects.filter(makerspace=space, subject_type="donation").count())


def _same_gift(first, again):
    # The guest status link is re-signed per response (a signing timestamp); every other field is the first gift's.
    one, two = dict(first.json()), dict(again.json())
    return one.pop("status_token") is not None and two.pop("status_token") is not None and one == two


def test_member_give_with_one_key_creates_one_gift_and_replays_it():
    space, _, donor = setup("give-key-member")
    api = client(donor)
    body = {"amount": "500", "note": "first"}
    first = api.post(give_url(space), body, format="json", HTTP_IDEMPOTENCY_KEY="intent-1")
    again = api.post(give_url(space), body, format="json", HTTP_IDEMPOTENCY_KEY="intent-1")
    assert first.status_code == 201, first.content
    assert again.status_code == 200, again.content
    assert _same_gift(first, again)
    assert _gifts(space) == (1, 1)


def test_the_same_key_with_a_changed_intent_is_refused():
    space, _, donor = setup("give-key-changed")
    api = client(donor)
    assert api.post(give_url(space), {"amount": "500"}, format="json", HTTP_IDEMPOTENCY_KEY="intent-2").status_code == 201
    changed = api.post(give_url(space), {"amount": "600"}, format="json", HTTP_IDEMPOTENCY_KEY="intent-2")
    assert changed.status_code == 409 and changed.json()["code"] == "idempotency_key_reused"
    assert _gifts(space) == (1, 1)


def test_guest_retry_replays_the_first_gift_without_spending_the_code_again(monkeypatch):
    fixed_code(monkeypatch)
    space, _, _ = setup("give-key-guest")
    APIClient().post(f"/api/v1/public/{space.slug}/donations/email-code", {"donor_email": "g@example.test"},
                     format="json")
    body = {"amount": "700", "donor_name": "Guest", "donor_email": "g@example.test", "email_code": CODE}
    first = APIClient().post(give_url(space), body, format="json", HTTP_IDEMPOTENCY_KEY="guest-intent")
    again = APIClient().post(give_url(space), body, format="json", HTTP_IDEMPOTENCY_KEY="guest-intent")
    assert first.status_code == 201, first.content
    assert again.status_code == 200, again.content
    assert _same_gift(first, again)
    # Another code under the same key is not the same intent: no replay, no second gift.
    other = APIClient().post(give_url(space), {**body, "email_code": "000000"}, format="json",
                             HTTP_IDEMPOTENCY_KEY="guest-intent")
    assert other.status_code == 409
    assert _gifts(space) == (1, 1)


def test_a_malformed_key_is_refused_before_any_gift():
    space, _, donor = setup("give-key-bad")
    refused = client(donor).post(give_url(space), {"amount": "500"}, format="json", HTTP_IDEMPOTENCY_KEY="x" * 65)
    assert refused.status_code == 400 and refused.json()["code"] == "invalid_idempotency_key"
    assert _gifts(space) == (0, 0)
