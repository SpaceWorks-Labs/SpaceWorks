"""Lockout/tag-out (safety.tagout): a machine held out of use until a manager signs it off.

A tag-out is one `MachineDowntime` row of kind `tagout` (the downtime ledger is the history; no second table). While
it is open the machine cannot start a session, job or supervised session and takes no new booking
(`require_not_tagged_out`, called from `lockout.require_not_locked_out` and the booking admission seam). The reason is
for staff and the member banner; nothing here ever unlocks a machine by itself.

* Tag out: anyone who may operate the machine (safety first, so the bar is low). Takes precedence over an open
  maintenance/offline period, which is closed and re-opened on release if the machine is still down.
* Release: only an actor who may MANAGE the machine, with a written sign-off note (kept in the audit entry).
* Audit: the existing `machine_downtime.started/ended` actions with `kind="tagout"`; the free-text reason and sign-off
  note stay in the raw audit row (the presentation catalogue lists ids and kind only).
`downtime.track` leaves an open tag-out alone, so a status change cannot silently end it.
"""
import logging
from datetime import timedelta

from django.db import transaction
from django.utils import timezone
from django.utils.translation import gettext
from rest_framework import status
from rest_framework.exceptions import APIException, PermissionDenied, ValidationError

from apps.audit.services import record
from apps.makerspaces.folded_capabilities import require_capability_locked

logger = logging.getLogger(__name__)

FEATURE = "safety.tagout"
KIND = "tagout"


class MachineTaggedOut(APIException):
    status_code = status.HTTP_409_CONFLICT
    default_code = "machine_tagged_out"

    def __init__(self, row):
        super().__init__({"detail": gettext("This machine is tagged out for safety and cannot be used."),
                          "code": "machine_tagged_out", "since": row.started_at.isoformat()}, "machine_tagged_out")


class TagoutSwitchOffRefused(APIException):
    """409: the capability cannot be switched off while a machine is tagged out (open lockouts never lift silently)."""
    status_code = status.HTTP_409_CONFLICT
    default_code = "tagout_open"

    def __init__(self, machines):
        super().__init__({"detail": gettext("Release every tagged-out machine before turning lockout / tag-out off."),
                          "code": "tagout_open", "machines": machines}, "tagout_open")


def machines_blocking_switch_off(space_id, new_features):
    """Tagged-out machines that block `new_features` (a feature list without `safety.tagout`) for this space."""
    from .models import MachineDowntime
    if not space_id or FEATURE in set(new_features or []):
        return []
    from apps.makerspaces.models import Makerspace
    stored = Makerspace.objects.filter(pk=space_id).values_list("enabled_features", flat=True).first()
    if FEATURE not in set(stored or []):
        return []
    rows = MachineDowntime.objects.filter(makerspace_id=space_id, kind=KIND, ended_at__isnull=True)
    return [{"id": machine_id, "name": name} for machine_id, name in
            rows.order_by("machine__name").values_list("machine_id", "machine__name")]


def tagout_active(makerspace):
    from apps.makerspaces.platform import feature_enabled
    return feature_enabled(makerspace, FEATURE)


def open_tagout(machine):
    """The open tag-out row, or None (also None while the capability is off: off = inert)."""
    from .models import MachineDowntime
    if not tagout_active(machine.makerspace):
        return None
    return MachineDowntime.objects.filter(machine=machine, kind=KIND, ended_at__isnull=True).first()


def require_not_tagged_out(machine):
    row = open_tagout(machine)
    if row is not None:
        raise MachineTaggedOut(row)


def _lock(machine):
    space = require_capability_locked(machine.makerspace_id, FEATURE)
    machine = type(machine).objects.select_for_update().get(pk=machine.pk, makerspace=space)
    machine.makerspace = space
    return machine


@transaction.atomic
def tag_out(machine, actor, reason):
    from . import access
    from .models import MachineDowntime
    from .service_errors import MachineRetired
    reason = str(reason or "").strip()
    if not reason:
        raise ValidationError({"reason": gettext("Say why the machine is tagged out.")})
    machine = _lock(machine)
    if not access.can_operate_machine(actor, machine):
        raise PermissionDenied()
    if not machine.is_active:
        raise MachineRetired()
    open_rows = list(MachineDowntime.objects.select_for_update().filter(machine=machine, ended_at__isnull=True))
    if any(row.kind == KIND for row in open_rows):
        raise ValidationError({"detail": gettext("This machine is already tagged out."), "code": "already_tagged_out"})
    now = timezone.now()
    for row in open_rows:  # the unique open-period constraint: the safety hold takes the slot
        row.ended_at, row.ended_by = now, actor
        row.save(update_fields=["ended_at", "ended_by"])
        record(actor, "machine_downtime.ended", makerspace=machine.makerspace, target=machine,
               meta={"downtime_id": row.pk, "kind": row.kind})
    row = MachineDowntime.objects.create(makerspace_id=machine.makerspace_id, machine=machine, kind=KIND,
                                         reason=reason[:300], started_by=actor)
    record(actor, "machine_downtime.started", makerspace=machine.makerspace, target=machine,
           meta={"downtime_id": row.pk, "kind": KIND, "reason": reason[:300]})
    # The tag-out is saved; every later step has its own savepoint, so none of them can take it back.
    # Unsafe means unsafe now: live sessions stop here, flagged so staff confirm the charge.
    from .out_of_service import stop_open_sessions
    from .supervised_close import close_for_outage
    closed = [
        _step(machine, "sessions", lambda: stop_open_sessions(machine, actor, cause="machine_tagged_out"))[0],
        _step(machine, "supervised", lambda: close_for_outage(machine, actor=actor, cause="machine_tagged_out"))[0],
    ]
    row.adapter_hold = _hold_adapters(machine, actor)
    if not all(closed):
        row.adapter_hold = {**(row.adapter_hold or {}), "session_not_closed": True}
    _step(machine, "notify", lambda: _notify(machine, "tagged_out", row))
    return row


def _step(machine, step, run):
    """Run one step after the save in a savepoint: ``(it worked, its result)``. A failure is logged, never raised."""
    try:
        with transaction.atomic():
            return True, run()
    except Exception as exc:  # noqa: BLE001 - the machine stays tagged out whatever a later step does
        logger.error("tagout_step_failed",
                     extra={"machine_id": machine.pk, "step": step, "error_type": type(exc).__name__})
        return False, None


def _hold_adapters(machine, actor):
    """Cancel waiting adapter starts and jobs and queue the stops owed; see ``devices.tagout_hold``."""
    from apps.separability.registry import runtime_active
    if not runtime_active("devices"):
        return None
    from apps.devices.tagout_hold import FAILED_STEP, hold_machine
    worked, told = _step(machine, "adapters", lambda: hold_machine(machine, actor))
    if worked:
        return told
    # The safety sweep reads this row and tries the clean-up again.
    _step(machine, "adapters_audit", lambda: record(
        actor, "devices.adapter_safety_failed", makerspace=machine.makerspace, target=machine,
        meta={"step": FAILED_STEP, "machine_id": machine.pk}))
    return {"stop_queued": False, "may_still_run": True}


@transaction.atomic
def release(machine, actor, note):
    from . import access
    from .models import MachineDowntime
    note = str(note or "").strip()
    if not note:
        raise ValidationError({"note": gettext("A sign-off note is required to release a tag-out.")})
    machine = _lock(machine)
    if not access.can_manage_machine(actor, machine):
        raise PermissionDenied()
    row = MachineDowntime.objects.select_for_update().filter(machine=machine, kind=KIND, ended_at__isnull=True).first()
    if row is None:
        raise ValidationError({"detail": gettext("This machine is not tagged out."), "code": "not_tagged_out"})
    row.ended_at, row.ended_by = timezone.now(), actor
    row.save(update_fields=["ended_at", "ended_by"])
    record(actor, "machine_downtime.ended", makerspace=machine.makerspace, target=machine,
           meta={"downtime_id": row.pk, "kind": KIND, "note": note[:300]})
    if machine.status in ("maintenance", "offline"):  # still down: keep the ledger honest
        # Carry over why and until when from the period the tag-out closed, so the repair window stays.
        closed = MachineDowntime.objects.filter(
            machine=machine, ended_at__lte=row.started_at, ended_at__gte=row.started_at - timedelta(seconds=5),
        ).exclude(kind=KIND).order_by("-ended_at", "-pk").first()
        reopened = MachineDowntime.objects.create(makerspace_id=machine.makerspace_id, machine=machine,
                                                  kind=machine.status, started_by=actor,
                                                  reason=closed.reason if closed else "",
                                                  expected_back_at=closed.expected_back_at if closed else None)
        record(actor, "machine_downtime.started", makerspace=machine.makerspace, target=machine,
               meta={"downtime_id": reopened.pk, "kind": machine.status})
    _notify(machine, "released", row)
    return row


def history(machine, limit=50):
    from .models import MachineDowntime
    return MachineDowntime.objects.filter(machine=machine, kind=KIND)[:limit]


def _notify(machine, event, row):
    from apps.integrations.notification_catalog_safety import notify_tagout
    notify_tagout(machine, event, row)


def open_map(makerspace, machine_ids):
    """`{machine_id: started_at}` of the open tag-outs among `machine_ids` (one query; empty while off)."""
    from .models import MachineDowntime
    if not machine_ids or not tagout_active(makerspace):
        return {}
    return dict(MachineDowntime.objects.filter(machine_id__in=machine_ids, kind=KIND, ended_at__isnull=True)
                .values_list("machine_id", "started_at"))
