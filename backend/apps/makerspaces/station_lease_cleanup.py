"""Bounded per-tenant cleanup of expired kiosk operator leases and revocations."""
from apps.operations.cloud_jobs import bounded


from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from apps.core.lock_order import lock_makerspace_rows
from apps.makerspaces.models_station_leases import (
    StationOperatorLease,
    StationSessionRevocation,
)


@transaction.atomic
def _delete_held(space_id, rows, label):
    """An archived space is still cleaned. A paused or frozen one is skipped; its rows stay due."""
    list(lock_makerspace_rows((space_id,), role="write", no_key=True, archived_cleanup=(space_id,)))
    return bounded.delete(rows, label)[0]


def purge_expired_operator_leases(*, now=None, tenant_limit=500):
    """Delete leases past ``expires_at + retention`` and revocations past expiry.

    One skip-and-count source-gate boundary per makerspace, in bounded PK order, so a
    migrating tenant is skipped (and counted) rather than written to. A paused one is cleaned.
    """
    from apps.operations.sweep_isolation import keep_going
    from apps.tenant_migration.gate_runtime import fanout_tenant_write

    now = now or timezone.now()
    lease_cutoff = now - timedelta(seconds=settings.KIOSK_OPERATOR_LEASE_RETENTION_SECONDS)
    counts = {"leases": 0, "revocations": 0, "skipped": 0, "failed": 0}
    lease_tenants = StationOperatorLease.objects.filter(
        expires_at__lt=lease_cutoff
    ).order_by("makerspace_id").values_list("makerspace_id", flat=True).distinct()
    revocation_tenants = StationSessionRevocation.objects.filter(
        expires_at__lt=now
    ).order_by("station__makerspace_id").values_list("station__makerspace_id", flat=True).distinct()
    limit = bounded.limit(tenant_limit)
    tenant_ids = sorted(set(lease_tenants[:limit]) | set(revocation_tenants[:limit]))[:limit]
    for makerspace_id in bounded.items(tenant_ids):
        with keep_going("kiosk_operator_lease_cleanup", makerspace_id=makerspace_id), fanout_tenant_write(
            makerspace_id, operation="kiosk_operator_lease_cleanup", counts=counts
        ) as should_process:
            if not should_process:
                continue
            counts["leases"] += _delete_held(makerspace_id, StationOperatorLease.objects.filter(
                makerspace_id=makerspace_id, expires_at__lt=lease_cutoff
            ), f"station-leases:{makerspace_id}")
            counts["revocations"] += _delete_held(makerspace_id, StationSessionRevocation.objects.filter(
                station__makerspace_id=makerspace_id, expires_at__lt=now
            ), f"station-revocations:{makerspace_id}")
    return counts
