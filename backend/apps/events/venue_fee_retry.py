"""Re-raise a venue fee whose first attempt failed (payments audit 0.12.0 B-9).

`venue_fees.on_event_published` charges after commit. Failed attempts are visible in the fee
panel and audit history. Automatic retry rotates through configured fees for published, upcoming
events after a ten-minute grace period. A business-rule refusal needs staff review. A fee whose event
is over is no longer tried; `venue_fee_stopped` says so once.
"""

import logging
from datetime import timedelta

from django.db import transaction
from django.http import Http404
from django.utils import timezone

from apps.core.lock_order import lock_makerspaces
from apps.accounts import rbac
from apps.audit.services import record
from apps.makerspaces.models import Makerspace
from apps.makerspaces.platform import feature_enabled
from apps.operations.cloud_jobs import bounded
from apps.tenant_migration.gate_runtime import fanout_tenant_write

from .models import Event
from .models_venue_fees import EventVenueFee
from .orders_errors import OrderRefused
from .venue_fee_notice import notify_blocked
from .venue_fee_stopped import resume_moved_events, stop_over_events

logger = logging.getLogger(__name__)
GRACE = timedelta(minutes=10)


def attempt_charge(fee, *, actor):
    from .venue_fees import charge

    try:
        charge(fee.event, actor=actor)
    except Exception as exc:
        blocked = isinstance(exc, (OrderRefused, Http404))
        code = exc.code if isinstance(exc, OrderRefused) else "not_found" if blocked else "charge_failed"
        _record_failure(fee, actor, code, blocked)
        logger.error("event_venue_fee_charge_failed", extra={"fee_id": fee.pk, "failure_code": code})
        return False
    return True


@transaction.atomic
def _record_failure(fee, actor, code, blocked):
    lock_makerspaces((fee.makerspace_id,), role="write")
    row = EventVenueFee.objects.select_for_update().filter(
        pk=fee.pk, makerspace_id=fee.makerspace_id, status=EventVenueFee.Status.CONFIGURED, updated_at=fee.updated_at,
    ).first()
    if row is None:
        return
    newly_blocked = blocked and not row.charge_retry_blocked
    row.charge_attempts += 1
    row.last_charge_error, row.charge_retry_blocked = code, blocked
    row.save(update_fields=["charge_attempts", "last_charge_error", "charge_retry_blocked", "updated_at"])
    record(actor, "event.venue_fee_charge_failed", makerspace=row.makerspace, target=row,
           meta={"event_id": row.event_id, "code": code, "attempt": row.charge_attempts, "retry_blocked": blocked})
    if newly_blocked:
        notify_blocked(row)


def retry_unraised_venue_fees(*, limit=50):
    counts = {"charged": 0, "failed": 0}
    now = timezone.now()
    for space in bounded.page(rbac.scope_for_scheduled_work(Makerspace.objects.all(), field="pk").order_by("pk"),
                              "venue-fee-spaces"):
        if not feature_enabled(space, "events.venue_fees"):
            continue
        try:
            with fanout_tenant_write(space.pk, operation="retry_venue_fees", counts=counts) as allowed:
                if not allowed:
                    continue
                try:  # its own savepoints: a fault here must not stop this space's charges
                    resume_moved_events(space, now=now)
                    stop_over_events(space, before=now - GRACE, now=now)
                except Exception as exc:
                    counts["failed"] += 1
                    logger.error("event_venue_fee_stop_failed", extra={
                        "makerspace_id": space.pk, "failure_type": type(exc).__name__})
                fees = EventVenueFee.objects.filter(
                    makerspace=space, status=EventVenueFee.Status.CONFIGURED, updated_at__lt=now - GRACE,
                    charge_retry_blocked=False,
                    event__status=Event.Status.PUBLISHED, event__ends_at__gt=now,
                ).select_related("event").order_by("updated_at", "pk")[:bounded.limit(limit)]
                for fee in fees:
                    counts["charged" if attempt_charge(fee, actor=None) else "failed"] += 1
        except Exception as exc:
            counts["failed"] += 1
            logger.error("event_venue_fee_retry_tenant_failed", extra={
                "makerspace_id": space.pk, "failure_type": type(exc).__name__})
    return counts
