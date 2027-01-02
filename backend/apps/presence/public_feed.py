"""Anonymous, allow-listed "now" projections shared by the public page and paired displays (307a).

Machines say only WHAT is in use, never who: sessions, bookings, tag-outs and lockouts are read only
as "does this machine have one" (persona-fx-machines F8), never a name, user, job or booking field. The
calendar lists only events the public listing already shows (`events.website_visibility.listed_events`):
published, listed and not yet over, so a finished event never reappears on a screen (L-D4).
"""
from datetime import datetime, timedelta

from django.utils import timezone

from apps.events.website_visibility import listed_events
from apps.machines.models import Machine
from apps.makerspaces.platform import module_enabled
from apps.makerspaces.local_time import falls_within, local_day_bounds, to_local

IN_USE = {Machine.Status.RUNNING, Machine.Status.RESERVED}
OUT_OF_SERVICE = {Machine.Status.MAINTENANCE, Machine.Status.OFFLINE}
MAX_MACHINES = 60
MAX_EVENTS = 200
MIN_YEAR, MAX_YEAR = 2000, 2100  # L-D4: a far-off month (9999-12) overflowed date arithmetic into a 500


def _bucket(status):
    if status in IN_USE:
        return "in_use"
    return "out_of_service" if status in OUT_OF_SERVICE else "free"


def _held_ids(space, machines):
    """Machines held out by an open safety tag-out or an overdue blocking maintenance lockout."""
    from apps.machines.lockout import blocking_schedules, lockout_active
    from apps.machines.tagout import open_map
    ids = [m.pk for m in machines]
    held = set(open_map(space, ids))
    if lockout_active(space):
        from apps.maintenance.models import MaintenanceSchedule
        candidates = set(MaintenanceSchedule.objects.filter(machine_id__in=ids, is_active=True, blocks_use=True)
                         .values_list("machine_id", flat=True))  # only these few need the full check
        held |= {m.pk for m in machines if m.pk in candidates and m.pk not in held and blocking_schedules(m)}
    return held


def _busy_ids(space, machines, now):
    """Machines with a live session or a confirmed booking covering now (two queries, any count)."""
    from apps.machines.models import MachineSession
    from apps.makerspaces.constants import MACHINE_TIME_BOOKING_FEATURE
    from apps.makerspaces.platform import feature_enabled
    from apps.separability.registry import runtime_active
    ids = [m.pk for m in machines]
    busy = set(MachineSession.objects.filter(machine_id__in=ids, makerspace=space, ended_at__isnull=True)
               .values_list("machine_id", flat=True))
    if runtime_active("bookings") and feature_enabled(space, MACHINE_TIME_BOOKING_FEATURE):
        from apps.bookings.models import Booking
        from apps.machines.booking_gate import MACHINE_ACCESS_BOOKING_STATUSES
        busy |= set(Booking.objects.filter(space__machine_id__in=ids, space__is_active=True, starts_at__lte=now,
                                           ends_at__gt=now, status__in=MACHINE_ACCESS_BOOKING_STATUSES)
                    .values_list("space__machine_id", flat=True))
    return busy


def machines_now(space, *, now=None):
    """`None` while the machines module is off (the caller then omits the panel).

    persona-fx-machines F8: a tag-out or blocking lockout reads `out_of_service`, and a live session
    or a current confirmed booking reads `in_use`, though neither changes the machine's status."""
    if not module_enabled(space, "machines"):
        return None
    rows = list(Machine.objects.filter(makerspace=space, is_public=True, is_active=True).select_related(
        "machine_type", "makerspace").order_by("name", "pk"))
    held, busy = _held_ids(space, rows), _busy_ids(space, rows, now or timezone.now())

    def state(m):
        if m.pk in held:
            return "out_of_service"
        status = _bucket(m.status)
        return "in_use" if status == "free" and m.pk in busy else status
    items = [{"name": m.name, "type": m.machine_type.name, "status": state(m)} for m in rows]
    counts = {key: sum(1 for i in items if i["status"] == key) for key in ("in_use", "free", "out_of_service")}
    if len(items) > MAX_MACHINES:  # every machine is counted; the list keeps the free ones first, still by name
        keep = sorted(range(len(items)), key=lambda i: (items[i]["status"] != "free", i))[:MAX_MACHINES]
        items = [items[i] for i in sorted(keep)]
    return {**counts, "items": items}


def parse_month(value, today):
    """The first day of a `YYYY-MM` month inside MIN_YEAR..MAX_YEAR; anything else is this month."""
    try:
        year, month = (int(part) for part in str(value).split("-", 1))
        if MIN_YEAR <= year <= MAX_YEAR:
            return datetime(year, month, 1).date()
    except (TypeError, ValueError):
        pass
    return today.replace(day=1)


def calendar_events(space, month=None, *, now=None):
    """`None` while the events module is off; else `{month, events, live}` for public, listed events."""
    if not module_enabled(space, "events"):
        return None
    now = now or timezone.now()
    first = parse_month(month, to_local(space, now).date())
    start = local_day_bounds(space, first)[0]
    end = local_day_bounds(space, (first + timedelta(days=32)).replace(day=1))[0]
    rows = (listed_events(space).filter(falls_within(start, end))
            .order_by("starts_at", "pk")[:MAX_EVENTS])
    events = [{"token": str(e.public_token), "title": e.title, "starts_at": e.starts_at.isoformat(),
               "ends_at": e.ends_at.isoformat(), "timezone_name": e.timezone_name, "location": e.location,
               "delivery_mode": e.delivery_mode, "live": e.starts_at <= now <= e.ends_at} for e in rows]
    return {"month": first.strftime("%Y-%m"), "events": events,
            "live": [e for e in events if e["live"]]}
