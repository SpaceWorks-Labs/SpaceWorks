"""backend-B25: a member checkout whose delayed payment failed can be paid again."""
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from apps.payments.checkout_expiry import release_failed_checkout
from apps.payments.models import Payment
from apps.payments.services_webhooks import apply_webhook_event

from tests.payments.test_stripe_webhook_order_mod3 import _paid_event, _setup


def _row(**values):
    return SimpleNamespace(**{"status": Payment.Status.PENDING, "Status": Payment.Status, "save": Mock(),
                              "stripe_checkout_session_id": "cs_1", "stripe_payment_intent_id": None, **values})


def test_releasing_forgets_the_page_once_and_keeps_the_intent():
    row = _row()
    release_failed_checkout(row, "cs_1", "pi_1")
    release_failed_checkout(row, "cs_1", "pi_1")
    assert (row.stripe_checkout_session_id, row.checkout_url, row.stripe_payment_intent_id) == (None, "", "pi_1")
    assert row.save.call_count == 1


def test_an_older_failure_leaves_the_newer_page_alone():
    row = _row(stripe_checkout_session_id="cs_2")
    release_failed_checkout(row, "cs_1", "pi_1")
    assert row.stripe_checkout_session_id == "cs_2" and row.save.call_count == 0


@pytest.mark.django_db
def test_a_late_success_of_the_released_page_still_settles():
    space, payment = _setup("b25-async")
    Payment.objects.filter(pk=payment.pk).update(stripe_checkout_session_id="cs_m3", checkout_url="https://pay.invalid")
    failed = {"id": "evt_b25_fail", "type": "checkout.session.async_payment_failed",
              "data": {"object": {"id": "cs_m3", "payment_intent": "pi_m3"}}}
    apply_webhook_event(space, failed)
    payment.refresh_from_db()
    assert payment.checkout_url == "" and payment.stripe_checkout_session_id is None
    assert apply_webhook_event(space, failed) is None
    late = _paid_event("evt_b25_late")
    late["type"] = "checkout.session.async_payment_succeeded"
    assert apply_webhook_event(space, late).status == Payment.Status.PAID_ONLINE
