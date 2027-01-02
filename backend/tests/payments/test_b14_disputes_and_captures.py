"""B14-F4 and F5 without a database: late dispute events and a second Stripe capture."""
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from apps.payments import services_disputes, terminal_settlement
from apps.payments.models import Payment


@pytest.mark.parametrize("closed, raw_closed, late, reopens", [
    ("won", "won", "needs_response", False),
    ("lost", "lost", "under_review", False),
    ("closed", "charge_refunded", "needs_response", False),
    ("closed", "warning_closed", "warning_needs_response", False),
    ("closed", "warning_closed", "needs_response", True),
])
def test_an_older_event_never_reopens_a_closed_dispute(closed, raw_closed, late, reopens):
    dispute = SimpleNamespace(status=closed, provider_status=raw_closed)
    status = services_disputes.normalize("stripe", late)
    assert services_disputes._reopens_a_closed_dispute(dispute, status, late) is (not reopens)


def test_an_open_dispute_still_follows_the_provider():
    dispute = SimpleNamespace(status="open", provider_status="needs_response")
    assert services_disputes._reopens_a_closed_dispute(dispute, "under_review", "under_review") is False


@pytest.mark.parametrize("intent, flagged", [("pi_second", True), ("pi_first", False)])
def test_a_second_stripe_capture_on_a_paid_charge_asks_for_a_refund(monkeypatch, intent, flagged):
    record = Mock()
    monkeypatch.setattr(terminal_settlement.audit, "record", record)
    monkeypatch.setattr(terminal_settlement, "_recorded", lambda *args: False)
    payment = SimpleNamespace(status=Payment.Status.PAID_ONLINE, stripe_payment_intent_id="pi_first",
                              external_payment_id=None, makerspace=None)
    terminal_settlement.handle_stripe_paid_after_terminal(payment, event_id="evt", intent_id=intent)
    actions = [call.args[1] for call in record.call_args_list]
    assert ("payment.double_paid_refund_required" in actions) is flagged
