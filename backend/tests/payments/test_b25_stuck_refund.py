"""backend-B25 F3: a refund is released only when the provider has twice not known it, a key life after the last send."""
from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from django.utils import timezone

from apps.payments import refund_dispatch_lookup as lookup
from apps.payments import services_refunds
from apps.payments.models import Refund

WINDOW = services_refunds.DISPATCH_RETRY_WINDOW
NOW = timezone.now()


def _refund(last_sent, not_found=None, first_sent=timedelta(days=40)):
    return SimpleNamespace(
        pk=7, status=Refund.Status.PENDING, dispatch_requested=True, external_refund_id=None,
        dispatch_attempted_at=NOW - last_sent, created_at=NOW - first_sent, first_sent_at=NOW - first_sent,
        last_sent_at=NOW - last_sent, not_found_at=not_found and NOW - not_found, refresh_from_db=Mock())


@pytest.mark.parametrize(("refund", "answer", "outcome"), [
    # first send 30 hours after approval, lookup empty an hour later
    (_refund(timedelta(hours=1), first_sent=timedelta(hours=1)), (True, None), "resend"),
    # no longer re-sendable, but sent less than a key life ago
    (_refund(timedelta(hours=1)), (True, None), "wait"),
    # one empty list never releases
    (_refund(timedelta(days=2)), (True, None), "wait"),
    (_refund(timedelta(days=2), not_found=timedelta(minutes=10)), (True, None), "wait"),
    (_refund(timedelta(days=2), not_found=timedelta(hours=2)), (True, None), "failed"),
    (_refund(timedelta(days=2), not_found=timedelta(hours=2)), (False, None), "wait"),
    (_refund(timedelta(days=2)), (True, ("re_1", "succeeded")), "succeeded"),
])
def test_what_a_sent_refund_becomes(monkeypatch, refund, answer, outcome):
    monkeypatch.setattr(lookup, "look_up_sent_refund", lambda *_, **__: answer)
    back_off = Mock()
    monkeypatch.setattr(lookup, "_back_off", back_off)
    settle = Mock(side_effect=lambda row, **kw: SimpleNamespace(status=kw["status"]))
    monkeypatch.setattr(services_refunds, "settle_refund", settle)
    decided = lookup.follow_sent_refund(refund, actor=None, now=NOW, window=WINDOW)
    if outcome == "resend":
        assert decided is None
    assert (settle.call_args.kwargs["status"] if settle.called else None) == (
        outcome if outcome in ("failed", "succeeded") else None)
