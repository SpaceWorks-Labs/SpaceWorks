"""One UTC sweeper for explicit reminder sources, with isolated tenant failures."""
from apps.operations.cloud_jobs import bounded
from apps.operations.cloud_jobs.contracts import JobsUnavailable


import logging
from contextlib import contextmanager
from datetime import tzinfo
from itertools import islice
from zoneinfo import ZoneInfo

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from apps.accounts import rbac
from apps.core.lock_order import lock_makerspace
from apps.makerspaces.local_time import to_local
from apps.makerspaces.models import Makerspace
from apps.makerspaces.platform import feature_enabled, module_enabled
from apps.operations import reminder_handover as handover, reminder_registry
from apps.operations.reminder_services import (
    claim_reminders, complete_reminder, schedule_reminders, utc_time,
)
from apps.tenant_migration.gate_runtime import fanout_tenant_write

logger = logging.getLogger(__name__)


def run_reminder_sweep(*, now=None, limit=None, tz_resolver=None, source_keys=None):
    """A limit per tenant/source keeps busy tenants from starving their neighbours.

    tz_resolver(makerspace) returns a ZoneInfo name or tzinfo; only presentation/source
    policy uses it; by default the makerspace local-time service supplies its zone.
    Due instants, offsets and comparisons always use UTC. Frozen and
    not-restored tenants reach the gate so they are counted, rather than filtered out.
    """
    sources = reminder_registry.registered_sources()
    if source_keys is not None:
        sources = tuple(source for source in sources if source.key in source_keys)
        if not sources:
            return {"dispatched": 0, "skipped": 0, "failed": 0}
    if transaction.get_connection().in_atomic_block or not transaction.get_autocommit():
        raise RuntimeError("Reminder sweeps require autocommit.")
    now = utc_time(timezone.now() if now is None else now)
    limit = bounded.limit(settings.REMINDER_SWEEP_BATCH_SIZE if limit is None else limit)
    if type(limit) is not int or limit < 1:
        raise ValueError("Reminder sweep batch size must be a positive integer.")
    counts = {"dispatched": 0, "skipped": 0, "failed": 0}
    if source_keys is None:
        # Global retention belongs to F1, not the legacy loan-only sweep.
        from apps.notifications.retention import run_notification_retention
        try:
            result = run_notification_retention(now=now, limit=limit)
            if isinstance(result, dict):
                counts["failed"] += result.get("failed", 0)
        except JobsUnavailable:
            raise
        except Exception as exc:
            _record_failure(counts, "retention", exc)
    if not sources:
        return counts
    tenants = rbac.scope_for_scheduled_work(Makerspace.objects.all(), field="pk").order_by("pk")
    for makerspace in bounded.page(tenants, "reminder-tenants"):
        try:
            with fanout_tenant_write(
                makerspace.pk, operation="reminder_sweep", counts=counts,
            ) as should_process:
                if not should_process:
                    continue
                name = tz_resolver(makerspace) if tz_resolver else to_local(makerspace, now).tzinfo
                local_tz = ZoneInfo(name) if isinstance(name, str) else name
                if not isinstance(local_tz, tzinfo):
                    raise ValueError("Reminder timezone resolver must return a timezone.")
                # Validate custom resolvers without converting any stored timestamp.
                now.astimezone(local_tz)
                for source in bounded.items(sources):
                    if not _source_enabled(makerspace, source):
                        counts["skipped"] += 1
                        continue
                    try:
                        before = dict(counts)
                        _run_source(makerspace, source, now, local_tz, limit, counts)
                        if counts["failed"] == before["failed"]:
                            sent = counts["dispatched"] > before["dispatched"]
                            handover.close_if_settled(makerspace, source, now,
                                                      closed="sent" if sent else "no_longer_due")
                    except JobsUnavailable:
                        raise
                    except Exception as exc:
                        _record_failure(counts, source.key, exc, makerspace.pk)
        except JobsUnavailable:
            raise
        except Exception as exc:  # one gate or timezone failure never stops other tenants
            _record_failure(counts, "tenant", exc, makerspace.pk)
    return counts


def _record_failure(counts, source, exc, makerspace_id=None):
    counts["failed"] += 1
    logger.error("reminder_sweep_failed", extra={
        "source": source, "failure_type": type(exc).__name__, "makerspace_id": makerspace_id,
    })


def _source_enabled(makerspace, source):
    return (
        makerspace is not None
        and module_enabled(makerspace, source.module)
        and (not source.requires_notifications or module_enabled(makerspace, "notifications"))
        and (not source.feature or feature_enabled(makerspace, source.feature))
    )


def _current_tenant(makerspace):
    return rbac.scope_for_scheduled_work(
        Makerspace.objects.all(), makerspace_id=makerspace.pk, field="pk",
    ).first()


@contextmanager
def _admitted(makerspace):
    """One write of the sweep under the space's row lock: a space that stopped taking writes refuses, and the
    work is found again on a later round. The sweep's gate boundary alone admits nothing."""
    with transaction.atomic():
        lock_makerspace(makerspace.pk, role="write", no_key=True)
        yield


def _run_source(makerspace, source, now, local_tz, limit, counts):
    if source.waits_for_quiet_hours:
        from apps.integrations.quiet_hours import quiet_until
        if quiet_until(makerspace, "email", now):
            counts["skipped"] += 1
            return
    for subject in bounded.items(islice(source.discover(makerspace, now, limit, local_tz), limit)):
        try:
            with _admitted(makerspace):
                schedule_reminders(
                    makerspace=makerspace, source=source.key, subject=subject.subject,
                    kind=subject.kind, due_at=subject.due_at, offsets=subject.offsets,
                )
        except JobsUnavailable:
            raise
        except Exception as exc:
            _record_failure(counts, source.key, exc, makerspace.pk)
    # Discovery can be long-running; do not claim using an old module/feature
    # snapshot after staff disabled this source during discovery.
    current = _current_tenant(makerspace)
    if not _source_enabled(current, source):
        counts["skipped"] += 1
        return
    makerspace = current
    if source.hands_over_in_claim:
        for row_id in bounded.items(handover.due_ids(makerspace, source, now, limit)):
            _one_step(makerspace, source, row_id, now, local_tz, counts)
        return
    with _admitted(makerspace):
        handover.take_over(makerspace, source, now)
    for row in bounded.items(claim_reminders(makerspace=makerspace, source=source.key, now=now, limit=limit,
                              normalize_claim=source.normalize_claim)):
        try:
            outcome = handover.deliver(makerspace, source, row, now, local_tz,
                                       current=_current_tenant, enabled=_source_enabled)
        except handover.SourceOff:
            outcome = "skipped"
        except Exception as exc:
            _record_step_failure(counts, source, makerspace, row.pk, exc)
            handover.keep_due(makerspace, source, row.pk, now, claim_token=row.claim_token)
            continue
        counts[outcome] += 1
        with _admitted(makerspace):
            complete_reminder(
                makerspace=makerspace, reminder_id=row.pk, claim_token=row.claim_token,
                now=now, failed=outcome == "failed",
            )


def _one_step(makerspace, source, row_id, now, local_tz, counts):
    try:
        outcome = handover.hand_over(makerspace, source, row_id, now, local_tz,
                                     current=_current_tenant, enabled=_source_enabled)
    except handover.SourceOff:
        outcome = "skipped"
    except JobsUnavailable:
        raise
    except Exception as exc:
        _record_step_failure(counts, source, makerspace, row_id, exc)
        handover.keep_due(makerspace, source, row_id, now)
        return
    if outcome:
        counts[outcome] += 1


def _record_step_failure(counts, source, makerspace, reminder_id, exc):
    counts["failed"] += 1
    logger.error("reminder_dispatch_failed", extra={
        "makerspace_id": makerspace.pk, "reminder_id": reminder_id,
        "source": source.key, "failure_type": type(exc).__name__,
    })
