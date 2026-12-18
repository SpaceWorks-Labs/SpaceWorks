"""Rail removal cannot strand a real capture; unknown refunds never send twice."""
from unittest.mock import Mock

import pytest

from apps.audit.models import AuditLog
from apps.payments.models import Payment, ProcessedStripeEvent, Refund
from apps.payments.services import apply_webhook_event
from tests.payments.route_support_cx11b_g5 import no_domain_writes
from tests.payments.test_refunds import FakeStripe, paid_deposit, refund_url, stripe_space
from tests.payments.test_stripe_webhook_order_mod3 import _paid_event, _setup
from tests.return_helpers import authenticated_client

pytestmark = [pytest.mark.django_db, pytest.mark.area_payments, pytest.mark.area_payments_ledger]


@pytest.mark.parametrize("terminal", ["pending", "paid_offline"])
def test_capture_after_rail_removal_settles_or_flags_once_without_automatic_refund(terminal, monkeypatch):
    space, payment = _setup("wp5-late-capture")
    Payment.objects.filter(pk=payment.pk).update(stripe_checkout_session_id="cs_wp5", status=terminal)
    space.enabled_modules = [key for key in space.enabled_modules if key != "payments"]
    space.save(update_fields=["enabled_modules"])
    provider = Mock(side_effect=AssertionError("Callbacks cannot automatically move money out"))
    monkeypatch.setattr("apps.payments.services_refunds.get_provider", provider)
    event = _paid_event("evt_wp5", session="cs_wp5", intent="pi_wp5")
    apply_webhook_event(space, event)
    before = list(AuditLog.objects.order_by("pk").values())
    apply_webhook_event(space, event)
    payment.refresh_from_db()
    assert payment.status == ("paid_online" if terminal == "pending" else "paid_offline")
    assert ProcessedStripeEvent.objects.filter(makerspace=space, stripe_event_id="evt_wp5").count() == 1
    action = "payment.paid_online" if terminal == "pending" else "payment.double_paid_refund_required"
    assert AuditLog.objects.filter(makerspace=space, action=action).count() == 1
    assert list(AuditLog.objects.order_by("pk").values()) == before
    assert Refund.objects.filter(payment=payment).count() == 0
    provider.assert_not_called()


def test_unknown_refund_retry_preserves_reservation_and_exactly_one_provider_call(monkeypatch):
    space, staff = stripe_space("wp5-unknown-refund", monkeypatch, [TimeoutError("read timed out")])
    payment = paid_deposit(space, staff, intent="pi_wp5_unknown")
    caller, url = authenticated_client(staff), refund_url(payment)
    first = caller.post(url, {"amount": "10.00"}, format="json")
    assert first.status_code == 200
    refund = Refund.objects.get(payment=payment)
    assert (refund.status, refund.external_refund_id) == ("pending", None)
    assert AuditLog.objects.filter(action="payment.refund_requested", meta__outcome_unknown=True).count() == 1
    before = list(Refund.objects.values()), list(AuditLog.objects.order_by("pk").values())
    with no_domain_writes():
        replay = caller.post(url, {"amount": "10.00"}, format="json")
    assert (replay.status_code, replay.json()["code"]) == (400, "refund_exceeds_balance")
    assert (list(Refund.objects.values()), list(AuditLog.objects.order_by("pk").values())) == before
    assert len(FakeStripe.calls) == 1
