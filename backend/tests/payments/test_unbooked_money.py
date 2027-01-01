"""Money a provider reports that matches no payment, or a space that has moved away, reaches a person."""
import pytest
from django.urls import reverse

from apps.audit.models import AuditLog
from apps.notifications.models import Notification
from apps.payments.models import Payment
from tests.payments.test_webhook_during_a_move import (
    _closed_gate, _connect_debt, _debt, _post_stripe, _razorpay_debt, _session, _stripe_event)

pytestmark = pytest.mark.django_db(transaction=True)


def _ledger():
    return list(Payment.objects.order_by("pk").values("pk", "status"))


def _entries(action="payment.money_unbooked"):
    return AuditLog.objects.filter(action=action)


def test_money_that_matches_no_payment_is_answered_and_told_once():
    space, _payment, _deliver = _debt("donation", "unbooked")
    url = reverse("stripe-webhook", args=[space.public_code])
    ledger = _ledger()
    notes = {"payment_id": "999999", "makerspace_id": str(space.pk)}
    event = _stripe_event("evt_gone", "checkout.session.completed", _session("cs_gone", notes))
    for _again in range(2):
        assert _post_stripe(url, event).status_code == 200
    entry = _entries().get()
    assert entry.makerspace_id == space.pk
    assert (entry.meta["provider"], entry.meta["kind"], entry.meta["reference"], entry.meta["amount_minor"],
            entry.meta["currency"]) == ("stripe", "paid", "pi_cs_gone", 1250, "usd")
    assert Notification.objects.filter(makerspace=space, event="payment.money_unbooked").count() == 1
    assert _ledger() == ledger


@pytest.mark.parametrize("kind, obj", [
    ("charge.refunded", {"id": "ch_1", "payment_intent": "pi_old", "amount_refunded": 500, "currency": "usd"}),
    ("charge.dispute.created", {"id": "dp_1", "payment_intent": "pi_old", "amount": 500, "currency": "usd"}),
])
def test_a_refund_or_dispute_of_an_unknown_payment_is_told(kind, obj):
    space, _payment, _deliver = _debt("donation", "unbooked-" + kind.split(".")[1])
    obj = {**obj, "metadata": {"payment_id": "999999"}}
    response = _post_stripe(reverse("stripe-webhook", args=[space.public_code]), _stripe_event("evt_r", kind, obj))
    assert response.status_code == 200
    assert _entries().count() == 1


def test_another_applications_money_and_a_second_report_of_a_known_payment_stay_quiet():
    space, payment, deliver = _debt("membership", "unbooked-quiet")
    url = reverse("stripe-webhook", args=[space.public_code])
    assert _post_stripe(url, _stripe_event("evt_other", "checkout.session.completed",
                                           _session("cs_other", {"order": "7"}))).status_code == 200
    # The intent of a checkout page, reported before the page itself: the payment holds the page's id.
    intent = {"id": "pi_early", "object": "payment_intent", "amount_received": 500, "currency": "usd",
              "metadata": {"payment_id": str(payment.pk), "makerspace_id": str(space.pk)}}
    assert _post_stripe(url, _stripe_event("evt_early", "payment_intent.succeeded", intent)).status_code == 200
    assert deliver().status_code == 200
    assert not _entries().exists()


def test_razorpay_money_that_matches_no_payment_is_told_once():
    space, _payment, deliver = _razorpay_debt("unbooked-rzp")
    notes = {"payment_id": "999999", "makerspace_id": str(space.pk)}
    for event_id in ("evt_a", "evt_b"):  # the delivery id is unsigned: the same body is one report
        assert deliver(event_id, order="order_gone", notes=notes).status_code == 200
    entry = _entries().get()
    assert (entry.meta["provider"], entry.meta["reference"]) == ("razorpay", "pay_order_gone")


def test_money_for_a_space_that_has_moved_is_refused_and_told_to_the_operator_once():
    space, payment, deliver = _debt("donation", "moved-away")
    _closed_gate(space, "migrated_out")
    for _again in range(2):
        assert not 200 <= deliver().status_code < 300
    entry = _entries("payment.money_for_moved_space").get()
    assert entry.makerspace_id is None
    assert entry.meta["space_code"] == space.public_code
    payment.refresh_from_db()
    assert payment.status == Payment.Status.PENDING


def test_a_moved_space_also_hears_of_razorpay_and_connect_money_once():
    for slug, debt in (("moved-rzp", _razorpay_debt), ("moved-connect", _connect_debt)):
        space, payment, deliver = debt(slug)
        _closed_gate(space, "migrated_out")
        for _again in range(2):
            assert not 200 <= deliver().status_code < 300
        assert _entries("payment.money_for_moved_space").filter(meta__space_code=space.public_code).count() == 1
        payment.refresh_from_db()
        assert payment.status == Payment.Status.PENDING


def test_an_unsigned_delivery_to_a_moved_space_tells_nobody():
    space, _payment, _deliver = _debt("donation", "moved-forged")
    _closed_gate(space, "migrated_out")
    event = _stripe_event("evt_forged", "checkout.session.completed", _session("cs_forged", {"payment_id": "1"}))
    url = reverse("stripe-webhook", args=[space.public_code])
    assert not 200 <= _post_stripe(url, event, "whsec_wrong").status_code < 300
    assert not _entries("payment.money_for_moved_space").exists()
