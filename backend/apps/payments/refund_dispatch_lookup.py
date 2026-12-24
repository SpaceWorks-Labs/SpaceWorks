"""Ask the provider about a refund that was already sent once, before anything else is done with it."""
import logging

from django.db import transaction
from django.utils import timezone

from apps.audit import services as audit
from apps.audit.models import AuditLog
from apps.payments.models import Refund
from apps.payments.resolution import source_for_payment

logger = logging.getLogger("apps.payments.services_refunds")


def look_up_sent_refund(refund, *, actor, now, window_elapsed):
    """(readable, found): `found` is None when a complete listing does not know this refund."""
    from apps.payments_rail.failure_log import log_provider_failure
    from apps.payments_rail.provider_poll import find_refund

    try:
        return True, find_refund(refund, source_for_payment(refund.payment), True)
    except Exception as exc:
        # Back off an unreadable lookup without authorizing a new provider request.
        log_provider_failure(logger, "payment_refund_recovery_lookup_unverified", exc, refund_id=refund.pk)
        _back_off(refund, actor, now, "provider_key_window_elapsed" if window_elapsed else "provider_lookup_unverified")
        return False, None


def _back_off(refund, actor, now, reason):
    with transaction.atomic():
        if not Refund.objects.filter(
            pk=refund.pk, dispatch_requested=True, status=Refund.Status.PENDING,
            external_refund_id=refund.external_refund_id, dispatch_attempted_at=refund.dispatch_attempted_at,
        ).update(dispatch_attempted_at=max(now, timezone.now())):
            return
        payment = refund.payment
        # Once per reason: an unreadable provider is asked again for as long as it takes.
        if not AuditLog.objects.filter(
            makerspace_id=payment.makerspace_id, target_type="payments.payment", target_id=str(payment.pk),
            action="payment.refund_dispatch_blocked", meta__refund_id=refund.pk, meta__reason=reason,
        ).exists():
            audit.record(actor, "payment.refund_dispatch_blocked", makerspace=payment.makerspace, target=payment,
                         meta={"refund_id": refund.pk, "provider": refund.provider, "reason": reason})
