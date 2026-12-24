"""backend-B25-r2 F3: after the resend window a refund is released only when the provider does not know it."""
from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from django.utils import timezone

from apps.payments import services_refunds
from apps.payments.models import Refund


@pytest.mark.parametrize(("answer", "status"), [
    ((True, None), "failed"), ((False, None), None), ((True, ("re_1", "succeeded")), "succeeded"),
])
def test_after_the_window_a_refund_is_looked_up_and_never_sent(monkeypatch, answer, status):
    now = timezone.now()
    refund = SimpleNamespace(
        pk=7, status=Refund.Status.PENDING, dispatch_requested=True, external_refund_id=None,
        dispatch_attempted_at=now - timedelta(days=40), created_at=now - timedelta(days=40),
        refresh_from_db=Mock())
    monkeypatch.setattr(Refund.objects, "get", lambda **_: refund)
    monkeypatch.setattr(services_refunds, "look_up_sent_refund", lambda *_, **__: answer)
    send = Mock()
    monkeypatch.setattr(services_refunds, "_send_to_provider", send)
    settle = Mock(return_value=SimpleNamespace(status=status))
    monkeypatch.setattr(services_refunds, "settle_refund", settle)
    services_refunds.dispatch_refund(refund, actor=None, now=now)
    assert send.call_count == 0
    assert (settle.call_args.kwargs["status"] if settle.called else None) == status
