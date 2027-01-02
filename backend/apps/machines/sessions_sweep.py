"""Forgot to stop (#158.5): the sweep that ends live sessions nobody stopped.

A live member/staff session stops itself at the EARLIEST of:

* its type's `session_max_minutes` after the start (default 240);
* the member's check-out -- their presence session ended or expired (only while the
  `presence` module is on: without check-in there is no check-out);
* the space's closing time, from the opening hours the job ETA uses (a space with no
  hours recorded never closes).

The session ends at that moment (not when the sweep happens to run), so the time billed
is the time the machine could have been in use. Auto-stopped sessions are FLAGGED and
held for staff to check and confirm. Device sessions are closed by the machine's own
reports, never here. Open supervised sessions end at closing time, or once their
instructor lost the right and no use is running (`supervised_close`). Bounded per tick; every row runs in its own tenant boundary.
"""

import logging
from datetime import timedelta

from django.utils import timezone

from apps.accounts import rbac
from apps.makerspaces.constants import MACHINE_SESSIONS_FEATURE

logger = logging.getLogger(__name__)
LIMIT = 200
LABEL = "machine-sessions"


def _check_out(session, now):
    from apps.makerspaces.platform import module_enabled
    from apps.presence.models import PresenceSession
    from apps.separability.registry import runtime_active
    if not runtime_active("presence") or not module_enabled(session.makerspace, "presence"):
        return None
    presence = PresenceSession.objects.filter(
        member_id=session.member_id, makerspace_id=session.makerspace_id,
        started_at__lte=session.started_at, expires_at__gt=session.started_at,
    ).order_by("-started_at", "-pk").first()
    if presence is None or (presence.ended_at is not None and presence.ended_at < session.started_at):
        return None
    end = min(presence.ended_at or presence.expires_at, presence.expires_at)
    return end if end <= now else None


def due_stop(session, now=None):
    """`(reason, at)` for the earliest auto-stop that is due by `now`, else None."""
    from apps.machines.job_policy import policy_for
    from apps.makerspaces.opening_hours import closing_time
    now = now or timezone.now()
    limit = policy_for(session.makerspace, session.machine_type).session_max_minutes or 240
    candidates = [("max_length", session.started_at + timedelta(minutes=limit))]
    checked_out = _check_out(session, now)
    if checked_out is not None:
        candidates.append(("check_out", max(checked_out, session.started_at)))
    closes = closing_time(session.makerspace, session.started_at)
    if closes is not None:
        candidates.append(("closing", closes))
    reason, at = min(candidates, key=lambda pair: pair[1])
    return (reason, at) if at <= now else None


def _rows():
    from apps.machines.models import MachineSession
    from apps.makerspaces.scheduled_scope import live_space_ids
    from apps.operations.cloud_jobs import rotation
    rows = MachineSession.objects.filter(ended_at__isnull=True, makerspace_id__in=live_space_ids(MACHINE_SESSIONS_FEATURE)) \
        .exclude(source=MachineSession.Source.DEVICE).select_related("makerspace", "machine", "machine_type")
    # Most open sessions are not due yet: without turns the oldest LIMIT would hide every later one.
    return rotation.turn(rbac.scope_for_scheduled_work(rows), LABEL, LIMIT)


def _failed_charges(now):
    from django.db.models import CharField, Exists, OuterRef
    from django.db.models.functions import Cast
    from apps.machines.models import MachineSession
    from apps.machines.sessions_billing import CHARGE_FAILED, CHARGE_FREE, charge_audits
    from apps.makerspaces.scheduled_scope import live_space_ids
    from apps.operations.cloud_jobs import rotation
    from apps.payments.models import Payment

    logs = charge_audits(makerspace_id=OuterRef("makerspace_id"), session_id=Cast(OuterRef("pk"), CharField()))
    failures = logs.filter(action=CHARGE_FAILED)
    recent = failures.filter(created_at__gt=now - timedelta(minutes=15))
    payments = Payment.objects.filter(makerspace_id=OuterRef("makerspace_id"),
                                      subject_type=Payment.SubjectType.MACHINE_SESSION, subject_id=OuterRef("pk"))
    rows = MachineSession.objects.filter(
        makerspace_id__in=live_space_ids((MACHINE_SESSIONS_FEATURE, "charges.enabled", "charges.machines")),
        ended_at__isnull=False, billable=True, service_request__isnull=True,
    ).filter(Exists(failures), ~Exists(recent), ~Exists(logs.filter(action=CHARGE_FREE)), ~Exists(payments))
    # In turn: the sessions of a read-only or frozen space stay due and must not fill every run.
    return rotation.turn(rbac.scope_for_scheduled_work(rows).select_related("makerspace", "machine", "member"),
                         "machine-session-charges", LIMIT)


def run_session_sweep(*, now=None):
    from apps.machines import sessions_billing, sessions_state
    from apps.machines.sessions_service import stop
    from apps.operations.cloud_jobs import bounded
    from apps.tenant_migration.gate_runtime import fanout_tenant_write
    now = now or timezone.now()
    counts = {"skipped": 0, "auto_stopped": 0}
    for row in bounded.page(_rows(), LABEL):
        with fanout_tenant_write(row.makerspace_id, operation="auto_stop", counts=counts) as go:
            if not go:
                continue
            if not sessions_state.sessions_on(row.makerspace):
                continue
            try:
                due = due_stop(row, now)
                if due is not None:
                    stop(row, actor=None, reason=due[0], at=due[1])
                    counts["auto_stopped"] += 1
            except Exception:
                counts["skipped"] += 1
                logger.exception("machine_session_sweep_failed", extra={"session_id": row.pk})
    from apps.machines import tagout_sessions
    tagout_sessions.retry_open(now, counts, LIMIT)
    from apps.machines import supervised_close
    for row in bounded.page(supervised_close.open_rows(LIMIT), "machine-supervised-sessions"):
        with fanout_tenant_write(row.makerspace_id, operation="supervised_close", counts=counts) as go:
            if not go:
                continue
            try:
                counts["supervised_closed"] = (counts.get("supervised_closed", 0)
                                               + int(supervised_close.settle(row, now=now)))
            except Exception:
                counts["skipped"] += 1
                logger.exception("supervised_session_sweep_failed", extra={"session_id": row.pk})
    for row in bounded.page(_failed_charges(now), "machine-session-charges"):
        with fanout_tenant_write(row.makerspace_id, operation="machine_session_charge_recovery", counts=counts) as go:
            if go and sessions_state.sessions_on(row.makerspace) and not sessions_state.needs_review(row):
                sessions_billing.raise_charge(row, minutes=sessions_state.effective_minutes(row),
                                              member=sessions_state.effective_member(row), actor=None)
    try:  # decision 319: tell members their machine access is about to end (once per grant)
        from apps.machines.notifications_machine_access import notify_expiring
        counts["access_expiring_notices"] = notify_expiring(now)
    except Exception:
        logger.exception("machine_access_expiry_notice_failed")
    return counts
