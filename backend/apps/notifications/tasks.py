"""Legacy task IDs are inert; recovery always re-enters the canonical envelope worker."""
import logging

from celery import shared_task
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from apps.accounts import rbac
from apps.integrations.models_contract import NotificationDelivery
from apps.integrations.notification_cutover import boundary, sending_allowed
from apps.integrations.reminder_routing import lock_delivery_envelopes
from apps.notifications.envelope_push_leases import due_deliveries, hold_expired
from apps.notifications.models_push import MemberPushDelivery
from apps.tenant_migration.gate_runtime import fanout_tenant_write

logger = logging.getLogger(__name__)


@shared_task
def deliver_member_push(row_id):
    # Retain the old broker task name, without interpreting inbox IDs as new IDs.
    return False


@transaction.atomic
def _hold_unknown_push(children, space_id):
    now = timezone.now()
    expired = Q(status="sending") & (Q(lease_until__lte=now) | Q(lease_until__isnull=True))
    parent_ids = list(children.filter(Q(status="held") | expired).order_by()
                      .values_list("envelope_delivery_id", flat=True).distinct())
    if not parent_ids:
        return
    parents = rbac.scope_notification_policy(NotificationDelivery.objects.all(), makerspace_id=space_id).filter(
        pk__in=parent_ids,
    )
    lock_delivery_envelopes(parents, makerspace_ids=(space_id,))
    # Retention and account cleanup also change device rows after the parent delivery.
    parent_ids = list(parents.order_by("pk").select_for_update(no_key=True).values_list("pk", flat=True))
    parents = parents.filter(pk__in=parent_ids)
    children = children.filter(envelope_delivery_id__in=parent_ids)
    hold_expired(children, now=now)
    # Unknown outcomes quarantine the parent too, preventing fallback/retry.
    held_parent_ids = list(children.filter(status="held").order_by()
                           .values_list("envelope_delivery_id", flat=True).distinct())
    held = list(parents.filter(pk__in=held_parent_ids).exclude(
        state__in=["sent", "accepted", "delivered", "read"],
    ).values_list("pk", flat=True))
    # By key: these rows are locked above, and the write must read as that same lock, not a later one.
    NotificationDelivery.objects.filter(pk__in=held).update(
        state="held", retryable=False, next_attempt_at=None, last_error="ambiguous_timeout", updated_at=now)


@shared_task
def sweep_member_push():
    counts = {"enqueued": 0, "skipped": 0, "failed": 0}
    with boundary():
        if not sending_allowed():
            return counts
        candidates = MemberPushDelivery.objects.filter(
            envelope_delivery__channel="native_push", envelope_delivery__historical=False,
        )
        spaces = candidates.order_by().values_list("envelope_delivery__makerspace_id", flat=True).distinct()
        for space_id in spaces.iterator():
            try:
                with fanout_tenant_write(space_id, operation="member_push_recovery", counts=counts) as permitted:
                    if not permitted:
                        continue
                    children = rbac.scope_notification_policy(
                        candidates, makerspace_id=space_id, field="envelope_delivery__makerspace_id",
                    )
                    _hold_unknown_push(children, space_id)
                    due = due_deliveries(children).filter(envelope_delivery__state="retrying").filter(
                        Q(envelope_delivery__next_attempt_at=None) |
                        Q(envelope_delivery__next_attempt_at__lte=timezone.now()),
                    )
                    from apps.notifications.member_push import enqueue_parent
                    for parent_id in due.order_by().values_list("envelope_delivery_id", flat=True).distinct().iterator():
                        counts["enqueued" if enqueue_parent(parent_id) else "failed"] += 1
            except Exception as exc:
                counts["failed"] += 1
                logger.warning("member_push_sweep_failed", extra={
                    "makerspace_id": space_id, "failure_type": type(exc).__name__,
                })
    return counts
