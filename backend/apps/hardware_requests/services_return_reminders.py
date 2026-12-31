from datetime import timedelta

from django.utils.translation import gettext
from apps.operations.cloud_jobs import bounded
from django.db import transaction
from django.db.models import F, Q
from django.utils import timezone

from apps.accounts import rbac
from apps.audit import services as audit
from apps.hardware_requests import notifications
from apps.hardware_requests.models import HardwareRequest
from apps.notifications.emit import emit_notification
from apps.tenant_migration.gate_runtime import fanout_tenant_write
from apps.hardware_requests.constants import ACTIVE_LOAN_STATUSES


RETRY_DELAY = timedelta(hours=24)


def run_return_reminders(*, now=None, limit=200) -> dict:
    counts = _run_legacy_return_reminders(now=now, limit=limit)
    from apps.makerspaces.models_loan_policy import MakerspaceLoanPolicy
    from apps.operations.reminder_sweeper import run_reminder_sweep

    if rbac.scope_for_scheduled_work(MakerspaceLoanPolicy.objects.all()).exists():
        ladder = run_reminder_sweep(now=now, limit=max(int(limit), 1),
                                    source_keys=("loans.return", "loans.escalation"))
        counts["sent"] += ladder["dispatched"]
        counts["skipped"] += ladder["skipped"] + ladder["failed"]
    return counts


def _run_legacy_return_reminders(*, now=None, limit=200) -> dict:
    from apps.core.lock_order import lock_makerspaces
    from apps.operations.sweep_isolation import keep_going

    now = now or timezone.now()
    limit = max(int(limit), 1)
    # Keep frozen/not-restored tenants in the RBAC scan so the gate counts skips. Their rows stay due, so the
    # limit counts loans worked on, not rows read: 200 loans of a read-only space must not end the run.
    queryset = _legacy_rows(now).select_related("makerspace", "requester").order_by(
        F("return_reminder_retry_at").asc(nulls_first=True), "return_due_at", "id",
    )
    counts = {"sent": 0, "skipped": 0}
    attempted = 0
    for hardware_request in bounded.page(queryset, "return-reminders"):
        if attempted >= limit:
            break
        with keep_going("return_reminder", request_id=hardware_request.pk), fanout_tenant_write(
            hardware_request.makerspace_id,
            operation="return_reminder",
            counts=counts,
        ) as should_process:
            if not should_process:
                continue
            # A return, due-date edit or policy opt-in can commit after discovery.
            # Rebuild the subject under the boundary before claiming or sending.
            hardware_request = _legacy_rows(now).select_related("makerspace", "requester").filter(
                pk=hardware_request.pk, makerspace_id=hardware_request.makerspace_id,
            ).first()
            if hardware_request is None:
                counts["skipped"] += 1
                continue
            # Claim and durable notification intent share a transaction. Broker
            # failures are recovered by the outbox, never by re-sending a new intent.
            with transaction.atomic():
                lock_makerspaces((hardware_request.makerspace_id,), role="write", serialize=True)
                claimed = _legacy_rows(now).filter(
                    pk=hardware_request.pk, return_due_at=hardware_request.return_due_at,
                ).update(
                    return_reminder_sent_at=now, return_reminder_retry_at=None,
                )
                if not claimed:
                    continue
                sent = notifications.notify_return_due(hardware_request)
                retry_at = None if sent else now + RETRY_DELAY
                if retry_at:
                    rbac.scope_for_scheduled_work(HardwareRequest.objects.all(),
                        makerspace_id=hardware_request.makerspace_id).filter(pk=hardware_request.pk).update(
                        return_reminder_sent_at=None, return_reminder_retry_at=retry_at,
                    )
                audit.record(
                    None, "request.return_reminder_attempted",
                    makerspace=hardware_request.makerspace, target=hardware_request,
                    meta={"queued": bool(sent), "return_due_at": hardware_request.return_due_at.isoformat(),
                          "retry_at": retry_at.isoformat() if retry_at else None},
                )
            attempted += 1
            if sent:
                counts["sent"] += 1
                emit_notification(
                    hardware_request.makerspace,
                    level="warning",
                    event="loan.overdue",
                    title=gettext("Overdue loan reminder queued"),
                    body=gettext('Request #{pk} is overdue; a reminder was queued.').format(pk=hardware_request.pk),
                )
                continue
            counts["skipped"] += 1

    return counts


def _legacy_rows(now):
    from apps.makerspaces.scheduled_scope import live_space_ids

    return rbac.scope_for_scheduled_work(HardwareRequest.objects.all()).filter(
        makerspace__loan_policy__isnull=True,
        makerspace_id__in=live_space_ids(("request_workflow", "loans.enabled")),
        status__in=list(ACTIVE_LOAN_STATUSES),
        return_due_at__lte=now, return_reminder_sent_at__isnull=True,
    ).filter(Q(return_reminder_retry_at__isnull=True) | Q(return_reminder_retry_at__lte=now))
