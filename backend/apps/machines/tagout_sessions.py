"""Sessions on a tagged-out machine: closed one by one, tried again by the session sweep, never charged past the tag-out.

One savepoint for each session, so one that cannot be closed leaves an audit row and costs the others nothing.
"""
import logging

from django.db import transaction
from django.db.models import Exists, OuterRef, Q
from django.utils import timezone

from apps.audit.services import record

from .models import MachineDowntime, MachineSession, SupervisedSession
from .sessions_rules import SessionRefused
from .tagout import KIND

logger = logging.getLogger(__name__)
CAUSE = "machine_tagged_out"


def billable_end(machine_id, started_at, end):
    """``end``, or the moment the machine was tagged out if that came first (never before the session began)."""
    held_from = MachineDowntime.objects.filter(
        Q(started_at__gte=started_at) | Q(ended_at__isnull=True), machine_id=machine_id, kind=KIND,
    ).order_by("started_at").values_list("started_at", flat=True).first()
    return end if held_from is None else min(end, max(held_from, started_at))


def _one(session, run, actor):
    """Close one session in its own savepoint; False (logged and audited) when it stays open."""
    try:
        with transaction.atomic():
            run()
        return True
    except SessionRefused:
        return True  # already closed
    except Exception as exc:  # noqa: BLE001 - the other sessions are still closed; the sweep tries this one again
        logger.error("tagout_session_close_failed",
                     extra={"session_id": session.pk, "error_type": type(exc).__name__})
        try:
            with transaction.atomic():
                record(actor, "machine_session.close_failed", makerspace=session.makerspace, target=session,
                       meta={"machine_id": session.machine_id})
        except Exception:  # noqa: BLE001 - the trail must not stop the next session
            logger.exception("tagout_session_audit_failed", extra={"session_id": session.pk})
        return False


def _stop_member(session, actor):
    from .sessions_service import stop
    stop(session, actor=actor, reason=MachineSession.StopReason.STAFF, flag=True, cause=CAUSE)


def _close_supervised(row, actor):
    from . import supervised, supervised_close
    session = supervised._locked(row)
    if session.closed_at is None:
        supervised_close._close(session, timezone.now(), actor=actor, cause=CAUSE)


def close_open(machine, actor):
    """Close every live session of the machine now. False when one of them stays open."""
    from .sessions_state import sessions_on
    open_here = {"machine_id": machine.pk, "makerspace_id": machine.makerspace_id}
    members = MachineSession.objects.filter(ended_at__isnull=True, **open_here).order_by("pk") \
        if sessions_on(machine.makerspace) else []
    closed = [_one(row, lambda row=row: _stop_member(row, actor), actor) for row in members]
    closed += [_one(row, lambda row=row: _close_supervised(row, actor), actor)
               for row in SupervisedSession.objects.filter(closed_at__isnull=True, **open_here).order_by("pk")]
    return all(closed)


def _still_open(limit):
    """Open sessions, adapter ones included, on machines that are tagged out now."""
    from apps.accounts import rbac
    from apps.makerspaces.constants import MACHINE_SESSIONS_FEATURE
    from apps.makerspaces.scheduled_scope import live_space_ids

    from . import supervised

    held = Exists(MachineDowntime.objects.filter(machine_id=OuterRef("machine_id"), kind=KIND, ended_at__isnull=True))
    for model, open_row, feature, close in (
            (MachineSession, {"ended_at__isnull": True}, MACHINE_SESSIONS_FEATURE, _stop_member),
            (SupervisedSession, {"closed_at__isnull": True}, supervised.FEATURE, _close_supervised)):
        rows = model.objects.filter(held, makerspace_id__in=live_space_ids(feature), **open_row)
        for row in rbac.scope_for_scheduled_work(rows).select_related("makerspace").order_by("pk")[:limit]:
            yield row, close


def retry_open(now, counts, limit):
    """The session sweep's step: close what a tag-out could not close."""
    from apps.tenant_migration.gate_runtime import fanout_tenant_write
    try:
        for row, close in _still_open(limit):
            with fanout_tenant_write(row.makerspace_id, operation="auto_stop", counts=counts) as go:
                if go and _one(row, lambda row=row, close=close: close(row, None), None):
                    counts["tagged_out_closed"] = counts.get("tagged_out_closed", 0) + 1
    except Exception:  # noqa: BLE001 - never keeps the rest of the sweep from running
        logger.exception("tagout_session_sweep_failed")
