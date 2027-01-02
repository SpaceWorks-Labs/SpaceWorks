"""What a machine leaving or re-entering service does to the people relying on it.

persona-fx-machines F1/F3. `status_tracking.change_status` calls `on_status_change` for every
real status change, whatever the caller (the machine drawer, a work order, the Issue
service-state page, retirement), so the effects happen exactly once per transition:

* working -> a downtime state (`MACHINE_DOWNTIME_STATES`): every open session on the machine is
  stopped at that moment with the STAFF reason and flagged for "To check" (decision 2137), so
  its charge covers only the time up to the stop and still waits for a staff confirmation
  through the usual session charge seam; each booker of the machine's time until it is
  expected back is told, and booking staff get one summary. The affected bookings are returned
  for the caller to list.
* downtime -> downtime (maintenance <-> offline): nobody is told again (they already were), but
  the affected bookings are still returned so staff keep seeing them (r2 F3).
* downtime -> working: the bookers who were told it was down hear it is back.

Notices are outbound and fail safe (`maintenance.repairs`); with the maintenance app removed
nobody is emailed, while sessions are still stopped and the bookings still returned.
"""

from apps.machines.constants import MACHINE_DOWNTIME_STATES

#: Audit meta `cause` on a session stopped because its machine went out of service.
CAUSE = "machine_out_of_service"


def _down(status):
    return status in MACHINE_DOWNTIME_STATES


def _notices():
    from apps.separability.registry import runtime_active
    if not runtime_active("maintenance"):
        return None
    from apps.maintenance.repairs import machine_outage_notices
    return machine_outage_notices


def stop_open_sessions(machine, actor, *, cause=CAUSE, member=None):
    """Stop the machine's live sessions (only `member`'s when given); returns them."""
    from apps.machines.models import MachineSession
    from apps.machines.sessions_service import stop
    from apps.machines.sessions_state import sessions_on
    if not sessions_on(machine.makerspace):
        return []  # the switch cannot go off while a session is live, so none is open
    rows = MachineSession.objects.filter(machine_id=machine.pk, makerspace_id=machine.makerspace_id,
                                         ended_at__isnull=True)
    if member is not None:
        rows = rows.filter(member_id=getattr(member, "pk", member))
    return [stop(session, actor=actor, reason=MachineSession.StopReason.STAFF, flag=True, cause=cause)
            for session in rows.order_by("pk")]


def _down_since(machine):
    from .models_tracking import MachineStatusEvent
    return (MachineStatusEvent.objects.filter(machine_id=machine.pk, to_status__in=MACHINE_DOWNTIME_STATES)
            .exclude(from_status__in=MACHINE_DOWNTIME_STATES).order_by("-at", "-pk").first())


def _told_bookings(machine):
    """The live bookings the down notice reached: made before it went down, inside its window."""
    from .booking_gate import bookings_in_repair
    from .models import MachineDowntime
    went_down = _down_since(machine)
    if went_down is None:
        return []
    row = MachineDowntime.objects.filter(machine_id=machine.pk, ended_at__isnull=True).first()
    back = row.expected_back_at if row is not None else None
    return [booking for booking in bookings_in_repair(machine, back) if booking.created_at < went_down.at]


def on_status_change(machine, previous, status, *, actor, event=None, expected_back_at=None):
    """Run after the status row and its `MachineStatusEvent` are written; returns affected bookings."""
    from .booking_gate import bookings_in_repair
    notices = _notices()
    if _down(status):
        # r2 F3: every down state lists the bookings inside the outage; only the working -> down
        # edge stops sessions and tells people (maintenance <-> offline is the same outage).
        bookings = bookings_in_repair(machine, expected_back_at)
        if not _down(previous):
            stop_open_sessions(machine, actor)
            if notices is not None and bookings:
                notices.machine_down(machine, bookings, expected_back_at, event)
        return bookings
    if _down(previous) and not _down(status) and notices is not None:
        notices.machine_back(machine, _told_bookings(machine))
    return []
