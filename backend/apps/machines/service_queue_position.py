"""Canonical member-safe ranks for the machine-service waiting queue."""

from collections import defaultdict

from django.db.models import Q

from apps.machines.job_money_gate import held_ids
from apps.machines.job_order import ordering
from apps.machines.models import MachineServiceRequest


WAITING_STATUSES = (
    MachineServiceRequest.Status.PENDING,
    MachineServiceRequest.Status.ACCEPTED,
)


def queue_positions_for(requests) -> dict[int, int]:
    """Return positions within each bucket or pooled queue, accepted work first.

    Shares the one batched ranking query with ``queue_counts_for``: no per-scope query.
    """
    return {pk: counts["position"] for pk, counts in queue_counts_for(requests).items()}


def queue_counts_for(requests) -> dict[int, dict]:
    """Return queue counts with a bounded query count for a list of requests."""
    targets = [row for row in requests if row.status in WAITING_STATUSES]
    if not targets:
        return {}
    wanted = {row.pk for row in targets}
    counts = {}
    for ranked in _waiting_rows(_scope_keys(targets)).values():
        accepted = pending = 0
        for candidate in ranked:
            if candidate.pk in wanted:
                own_pending = candidate.status != MachineServiceRequest.Status.ACCEPTED
                counts[candidate.pk] = {
                    "position": accepted + pending + 1,
                    "approved_ahead": accepted,
                    "awaiting_review_ahead": pending if own_pending else 0,
                }
            if candidate.status == MachineServiceRequest.Status.ACCEPTED:
                accepted += 1
            else:
                pending += 1
    return {row.pk: counts[row.pk] for row in targets if row.pk in counts}


def _scope_key(row):
    return (row.makerspace_id, "bucket", row.bucket_id) if row.bucket_id else (
        row.makerspace_id, "queue", row.queue_id,
    )


def _scope_keys(rows):
    return {_scope_key(row) for row in rows}


def _waiting_rows(keys):
    by_tenant = defaultdict(lambda: {"queue": [], "bucket": []})
    for tenant, field, value in keys:
        by_tenant[tenant][field].append(value)
    scope = Q(pk__in=[])
    for tenant, ids in by_tenant.items():
        scope |= Q(makerspace_id=tenant) & (
            Q(queue_id__in=ids["queue"], bucket_id__isnull=True) | Q(bucket_id__in=ids["bucket"])
        )
    rows = MachineServiceRequest.objects.filter(scope, status__in=WAITING_STATUSES).only(
        "id", "status", "makerspace_id", "queue_id", "bucket_id", "created_at", "queued_at", "urgent", "prepay",
    ).order_by(*ordering())
    rows = list(rows)
    prepaid = [row.pk for row in rows if row.prepay and row.status == MachineServiceRequest.Status.ACCEPTED]
    held = held_ids(MachineServiceRequest.objects.filter(pk__in=prepaid)) if prepaid else set()
    grouped = defaultdict(list)
    for row in (row for row in rows if row.pk not in held):
        grouped[_scope_key(row)].append(row)
    return grouped
