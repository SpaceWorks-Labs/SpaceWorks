from datetime import timedelta
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.payments import refund_dispatch_recovery, stripe_client
from apps.payments.models import Refund
from apps.payments.services_refunds import DISPATCH_LEASE
from tests.payments.test_refunds import paid_deposit, stripe_space


@pytest.mark.django_db
def test_failed_provider_lookup_yields_its_recovery_slot(monkeypatch):
    space, actor = stripe_space("refund-lookup-backoff", monkeypatch, [])
    unreadable_payment = paid_deposit(space, actor, intent="pi_unreadable")
    ready_payment = paid_deposit(space, actor, intent="pi_ready")
    now = timezone.now()
    fields = dict(amount=Decimal("1"), currency="usd", provider="stripe", created_by=actor, dispatch_requested=True)
    unreadable = Refund.objects.create(
        payment=unreadable_payment, dispatch_attempted_at=now - 3 * DISPATCH_LEASE, **fields,
    )
    ready = Refund.objects.create(
        payment=ready_payment, dispatch_attempted_at=now - 2 * DISPATCH_LEASE, **fields,
    )
    refund_api = Mock()

    def list_refunds(*, params):
        if params["payment_intent"] == "pi_unreadable":
            raise TimeoutError("Refund listing timed out")
        return {"has_more": False, "data": []}

    refund_api.list.side_effect = list_refunds
    refund_api.create.return_value = {"id": "re_ready", "status": "succeeded"}
    monkeypatch.setattr(stripe_client, "build_client", lambda _source: SimpleNamespace(
        v1=SimpleNamespace(refunds=refund_api),
    ))
    monkeypatch.setattr(refund_dispatch_recovery, "BATCH_SIZE", 1)

    refund_dispatch_recovery.resume_refund_dispatches(now, makerspace_id=space.pk)
    refund_api.list.assert_called_once_with(params={"payment_intent": "pi_unreadable", "limit": 100})
    refund_api.create.assert_not_called()
    unreadable.refresh_from_db()
    later = max(now, unreadable.dispatch_attempted_at) + DISPATCH_LEASE + timedelta(seconds=1)
    # The failed lookup is eligible again by this sweep. The older ready row still goes first.
    refund_dispatch_recovery.resume_refund_dispatches(later, makerspace_id=space.pk)

    ready.refresh_from_db()
    assert (ready.status, ready.external_refund_id) == (Refund.Status.SUCCEEDED, "re_ready")
    assert [call[0] for call in refund_api.method_calls] == ["list", "list", "create"]
    assert refund_api.list.call_args.kwargs["params"] == {"payment_intent": "pi_ready", "limit": 100}
    assert refund_api.create.call_args.kwargs["options"]["idempotency_key"] == f"payment-refund-{ready.pk}"
    unreadable.refresh_from_db()
    assert (unreadable.status, unreadable.external_refund_id) == (Refund.Status.PENDING, None)
    assert unreadable.dispatch_attempted_at >= now
    event = AuditLog.objects.get(
        makerspace=space, action="payment.refund_dispatch_blocked",
        target_type="payments.payment", target_id=str(unreadable_payment.pk),
    )
    assert event.meta == {"refund_id": unreadable.pk, "provider": "stripe", "reason": "provider_lookup_unverified"}
