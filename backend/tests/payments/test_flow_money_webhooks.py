"""FLOW-MONEY: webhook edge states that must not corrupt a settled charge."""

import pytest

from apps.payments.models import Payment
from apps.payments.services_webhooks import apply_webhook_event
from tests.l5_local.helpers import dues, setup

pytestmark = pytest.mark.django_db


def _event(event_id, session_id):
    return {"id": event_id, "type": "checkout.session.expired", "data": {"object": {"id": session_id}}}


def test_a_late_expired_event_leaves_a_settled_charge_its_session_id():
    space, _manager, payer = setup("flow-wh-a")
    payment = dues(space, payer, "10.00", provider=Payment.Provider.STRIPE)
    Payment.objects.filter(pk=payment.pk).update(stripe_checkout_session_id="cs_done", status=Payment.Status.PAID_ONLINE)
    apply_webhook_event(space, _event("evt_late", "cs_done"))
    payment.refresh_from_db()
    assert payment.status == Payment.Status.PAID_ONLINE and payment.stripe_checkout_session_id == "cs_done"


def test_an_expired_event_still_closes_a_pending_checkout():
    space, _manager, payer = setup("flow-wh-b")
    payment = dues(space, payer, "10.00", provider=Payment.Provider.STRIPE)
    Payment.objects.filter(pk=payment.pk).update(stripe_checkout_session_id="cs_open")
    apply_webhook_event(space, _event("evt_open", "cs_open"))
    payment.refresh_from_db()
    assert payment.stripe_checkout_session_id is None and payment.stripe_checkout_session_expired_at is not None
