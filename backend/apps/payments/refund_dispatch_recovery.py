"""Resume already-approved provider dispatches under each tenant's write boundary."""

import logging

from django.db import transaction
from django.db.models import CharField, Exists, F, OuterRef, Q
from django.db.models.functions import Cast
from django.utils import timezone

from apps.accounts import rbac
from apps.audit import services as audit
from apps.audit.models import AuditLog
from apps.makerspaces.models import Makerspace
from apps.payments.models import Refund
from apps.payments.refund_policy import provider_capture_for_refund
from apps.payments.resolution import source_for_payment
from apps.payments.services_refunds import (
    DISPATCH_LEASE, DISPATCH_RETRY_WINDOW, dispatch_refund,
)
from apps.separability.registry import runtime_active
from apps.tenant_migration.gate_runtime import fanout_tenant_write

logger = logging.getLogger(__name__)
BATCH_SIZE = 100


def resume_refund_dispatches(now=None, *, makerspace_id=None):
    if not runtime_active("payments_rail"):
        return
    now = now or timezone.now()
    expired_audit = AuditLog.objects.filter(
        makerspace_id=OuterRef("payment__makerspace_id"), target_type="payments.payment",
        target_id=Cast(OuterRef("payment_id"), output_field=CharField()), action="payment.refund_dispatch_blocked",
        meta__reason="provider_key_window_elapsed",
    ).annotate(refund_id_text=Cast("meta__refund_id", output_field=CharField())).filter(
        refund_id_text=Cast(OuterRef("pk"), output_field=CharField()),
    )
    pending = Refund.objects.filter(
        status=Refund.Status.PENDING, dispatch_requested=True, external_refund_id__isnull=True,
        provider__in=(Refund.Provider.STRIPE, Refund.Provider.RAZORPAY),
    ).filter(Q(dispatch_attempted_at__isnull=True) | Q(
        dispatch_attempted_at__lte=now - DISPATCH_LEASE,
    ) & (Q(created_at__gt=now - DISPATCH_RETRY_WINDOW) | ~Exists(expired_audit)))
    spaces = rbac.scope_for_scheduled_work(
        Makerspace.objects.filter(pk__in=pending.values("payment__makerspace_id")), field="pk",
    )
    if makerspace_id is not None:
        spaces = spaces.filter(pk=makerspace_id)
    counts = {}
    for space_id in spaces.order_by("pk").values_list("pk", flat=True).iterator():
        try:
            with fanout_tenant_write(space_id, operation="refund_dispatch_recovery", counts=counts) as allowed:
                if not allowed:
                    continue
                refunds = pending.filter(payment__makerspace_id=space_id).select_related("payment__makerspace")
                _recover_batch(refunds.order_by(F("dispatch_attempted_at").asc(nulls_first=True), "pk"), now)
        except Exception as exc:  # One tenant cannot stop recovery for the others.
            logger.error("refund_dispatch_recovery_failed", extra={"makerspace_id": space_id,
                                                                   "failure_type": type(exc).__name__})


def _recover_batch(refunds, now):
    attempts = 0
    for refund in refunds.iterator(chunk_size=BATCH_SIZE):
        try:
            if refund.dispatch_attempted_at and now - refund.created_at >= DISPATCH_RETRY_WINDOW:
                _audit_blocked(refunds, refund, "provider_key_window_elapsed")
                continue
            source = source_for_payment(refund.payment)
            if source is None:
                _audit_blocked(refunds, refund, "provider_credentials_unavailable")
                continue
            if not provider_capture_for_refund(refund):
                _audit_blocked(refunds, refund, "provider_capture_unavailable")
                continue
            attempts += 1
            dispatch_refund(refund, actor=None, now=now)
        except Exception as exc:  # A failed refund cannot stop recovery for the others.
            logger.error("refund_dispatch_recovery_row_failed", extra={
                "makerspace_id": refund.payment.makerspace_id, "refund_id": refund.pk,
                "failure_type": type(exc).__name__,
            })
        if attempts == BATCH_SIZE:
            break


@transaction.atomic
def _audit_blocked(refunds, refund, reason):
    # Serialize with the other dispatch workers and recheck eligibility before auditing.
    locked = refunds.select_related(None).only("pk").select_for_update(of=("self",)).filter(pk=refund.pk).first()
    if locked is None:
        return
    payment = refund.payment
    action = "payment.refund_dispatch_blocked"
    if not AuditLog.objects.filter(
        makerspace_id=payment.makerspace_id, target_type="payments.payment", target_id=str(payment.pk),
        action=action, meta__refund_id=refund.pk, meta__reason=reason,
    ).exists():
        audit.record(None, action, makerspace=payment.makerspace, target=payment,
                     meta={"refund_id": refund.pk, "provider": refund.provider, "reason": reason})
