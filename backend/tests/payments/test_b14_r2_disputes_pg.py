"""B14 r2 F5: late inquiry events through the real dispute recorder."""
import pytest

from apps.payments import notifications_l5
from apps.payments.services_disputes import record_dispute_event
from tests.payments.test_refunds import paid_deposit, stripe_space

pytestmark = pytest.mark.django_db


@pytest.fixture
def charge(monkeypatch):
    space, staff = stripe_space("dispute-late", monkeypatch, [])
    return paid_deposit(space, staff)


def deliver(payment, *statuses, dispute_id="dp_1"):
    for index, raw in enumerate(statuses):
        dispute = record_dispute_event(payment, provider="stripe", dispute_id=dispute_id, raw_status=raw,
                                       event_id=f"{dispute_id}-{index}-{raw}-{len(statuses)}")
    dispute.refresh_from_db()
    return dispute


def test_a_late_inquiry_close_leaves_the_real_dispute_open(charge):
    dispute = deliver(charge, "warning_closed", "needs_response", "warning_closed")
    assert (dispute.status, dispute.provider_status) == ("open", "needs_response")


@pytest.mark.parametrize("final, late", [("lost", "warning_closed"), ("won", "needs_response")])
def test_an_outcome_is_not_overwritten(charge, final, late):
    dispute = deliver(charge, "needs_response", final, late)
    assert dispute.status == final


def test_the_reopening_tells_staff_once(charge, monkeypatch, django_capture_on_commit_callbacks):
    told = []
    monkeypatch.setattr(notifications_l5, "notify_dispute",
                        lambda dispute, reopened_at=None: told.append(reopened_at))
    with django_capture_on_commit_callbacks(execute=True):
        deliver(charge, "warning_closed")
    assert told == [None]
    with django_capture_on_commit_callbacks(execute=True):
        record_dispute_event(charge, provider="stripe", dispute_id="dp_1", raw_status="needs_response",
                             event_id="escalated")
        record_dispute_event(charge, provider="stripe", dispute_id="dp_1", raw_status="needs_response",
                             event_id="escalated")
    assert len(told) == 2 and told[1] is not None
