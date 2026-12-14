"""Resume already-approved provider dispatches under each tenant's write boundary."""

import logging

from django.db.models import Q
from django.utils import timezone

from apps.accounts import rbac
from apps.makerspaces.models import Makerspace
from apps.payments.models import Refund
from apps.payments.resolution import source_for_payment
from apps.payments.services_refunds import (
    DISPATCH_LEASE, DISPATCH_RETRY_WINDOW, dispatch_refund, settle_refund,
)
from apps.separability.registry import runtime_active
from apps.tenant_migration.gate_runtime import fanout_tenant_write

logger = logging.getLogger(__name__)
BATCH_SIZE = 100


def resume_refund_dispatches(now=None, *, makerspace_id=None):
    if not runtime_active("payments_rail"):
        return
    from apps.payments_rail.provider_poll import find_refund

    now = now or timezone.now()
    sendable = Refund.objects.filter(
        status=Refund.Status.PENDING, dispatch_requested=True, external_refund_id__isnull=True,
        provider__in=(Refund.Provider.STRIPE, Refund.Provider.RAZORPAY),
    ).filter(Q(dispatch_attempted_at__isnull=True) | Q(
        dispatch_attempted_at__lte=now - DISPATCH_LEASE, created_at__gt=now - DISPATCH_RETRY_WINDOW,
    ))
    spaces = rbac.scope_for_scheduled_work(
        Makerspace.objects.filter(pk__in=sendable.values("payment__makerspace_id")), field="pk",
    )
    if makerspace_id is not None:
        spaces = spaces.filter(pk=makerspace_id)
    counts = {}
    for space_id in spaces.order_by("pk").values_list("pk", flat=True).iterator():
        try:
            with fanout_tenant_write(space_id, operation="refund_dispatch_recovery", counts=counts) as allowed:
                if not allowed:
                    continue
                refunds = sendable.filter(payment__makerspace_id=space_id).select_related("payment").order_by("pk")
                for refund in refunds[:BATCH_SIZE]:
                    source = source_for_payment(refund.payment)
                    if source is None:
                        continue
                    found = find_refund(refund, source)
                    if found is not None:
                        external_id, status = found
                        settle_refund(refund, external_refund_id=external_id, status=status, actor=None)
                    else:
                        dispatch_refund(refund, actor=None, now=now)
        except Exception as exc:  # One tenant cannot stop recovery for the others.
            logger.error("refund_dispatch_recovery_failed", extra={"makerspace_id": space_id,
                                                                   "failure_type": type(exc).__name__})
