"""COMP-1 (decision 976): the scheduled half of the operational notices -- `warranty_expiring`.

Rides the hourly membership sweep (`makerspaces.tasks_membership`), like the guest-pass and join-follow-up sweeps, so no
beat entry is added. One tenant at a time inside the skip-and-count source-gate boundary. A warranty is announced once
per expiry date (the intent's revision carries the date), so every later hour finds its twin and stays silent, and
extending a warranty makes a new occurrence. Needs `machines.warranty` (machines' warranties) or `inventory.warranty`
(assets'); a warranty whose own host capability is off is not announced.
"""
import logging

from django.utils import timezone

logger = logging.getLogger(__name__)
SWITCHES = {"machine": "machines.warranty", "asset": "inventory.warranty"}


def run_warranty_notices(*, now=None):
    from apps.inventory.models import InventoryAsset
    from apps.makerspaces.local_time import to_local
    from apps.makerspaces.platform import feature_enabled
    from apps.makerspaces.scheduled_scope import live_space_ids
    from apps.makerspaces.servability import servable_queryset
    from apps.operations.notice_wiring import notify_warranty_expiring
    from apps.tenant_migration.gate_runtime import fanout_tenant_write
    from apps.warranty.models import Warranty
    from apps.warranty.status import WARRANTY_EXPIRY_SOON_DAYS
    from datetime import timedelta

    now = now or timezone.now()
    counts = {"notified": 0, "skipped": 0, "failed": 0}
    live = live_space_ids("machines.warranty") | live_space_ids("inventory.warranty")
    for space in servable_queryset().filter(pk__in=live).order_by("pk"):
        with fanout_tenant_write(space.pk, operation="warranty_notice_sweep", counts=counts) as go:
            if not go:
                continue
            try:
                today = to_local(space, now).date()
                rows = Warranty.objects.filter(
                    makerspace=space, warranty_expires_on__gte=today,
                    warranty_expires_on__lte=today + timedelta(days=WARRANTY_EXPIRY_SOON_DAYS),
                ).exclude(asset__status__in=(InventoryAsset.Status.RETIRED, InventoryAsset.Status.LOST)).exclude(
                    machine__is_active=False,
                ).select_related("machine", "asset", "makerspace")
                for row in rows:
                    host = "machine" if row.machine_id else "asset"
                    if feature_enabled(space, SWITCHES[host]):
                        notify_warranty_expiring(row)
                        counts["notified"] += 1
            except Exception:
                counts["failed"] += 1
                logger.exception("warranty_notice_sweep_failed", extra={"makerspace_id": space.pk})
    return counts
