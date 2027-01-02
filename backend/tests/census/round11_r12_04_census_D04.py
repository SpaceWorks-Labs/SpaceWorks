"""Round 12 shard 04 (decisions 832, 898): the dashboard / attention counters - ONE tenant world, local-day and rolling windows.

Every counter reads rows against the space's LOCAL day (``local_day_bounds`` of ``local_now``) or an ELAPSED window (7 / 30 days). The rows are stored at the New York
scenario day's END (the next local midnight, never the UTC midnight) and the clock sits at ``end - 1us``, ``end``, ``end + 1us``, so a day counter flips at local midnight and a
window counter at its own instant (``round11_r5_world``: a fresh tenant per check; ``flag``: the row is counted or not):

* today's bookings / events: ``starts_at < next local midnight`` (strict) and ``ends_at > local midnight`` (strict: what ended at midnight is not part of the next day)
* upcoming bookings / events: ``ends_at > now`` (strict); room outages in the week: ``started_at < now + 7 d`` and still out (``expected_back_at > now``)
* overdue loans ``return_due_at < now`` (strict); a loan is due TODAY while ``now <= return_due_at < next local midnight``
* guest passes today: ``pass_date`` is the LOCAL date; maintenance overdue: ``next_due <= local date`` (the due day counts); machine access expiring: ``now <= expires_at < now + 30 d``

``build_attention(area=...)`` runs the very same builders, so each area's checks credit it too.
"""
from datetime import timedelta
from uuid import uuid4
from zoneinfo import ZoneInfo

from tests.census.round11_mk_world_census_D04 import fill, freeze_module
from tests.census.round11_mm_world_census_D04 import new_machine
from tests.census.round11_r5_world_census_D04 import MODES, freeze, liveness, make
from tests.census.round11_r8_world_census_D04 import ZERO, loan, new_user
from tests.census.scenarios_census_D04 import EDGE, key

MODES.setdefault("always", (True, True, True))
MODES.setdefault("pulse", (False, True, False))
HOUR, DAY = timedelta(hours=1), timedelta(days=1)
NY = ZoneInfo("America/New_York")
_A, _P, _H = "operations.dashboard_attention", "operations.dashboard_programmes", "operations.dashboard_handover"


def _clock(patch, at):
    from apps.makerspaces import local_time
    freeze(patch, at)
    freeze_module(patch, local_time, at)  # ``local_now`` reads ``datetime.now(UTC)``, not ``timezone.now``


def _room(tenant, value):
    from apps.bookings.models import BookableSpace
    return BookableSpace.objects.create(makerspace=tenant.space, name="Room " + uuid4().hex[:6])


_WHO = {"space": _room, "name": lambda t, v: "Census", "email": lambda t, v: "census@example.test"}
_B_STARTS = make("apps.bookings.models.Booking", "starts_at", status="confirmed", ends_at=lambda t, v: v + HOUR, **_WHO)
_B_ENDS = make("apps.bookings.models.Booking", "ends_at", status="confirmed", starts_at=lambda t, v: v - HOUR, **_WHO)
_E_STARTS = make("apps.events.models.Event", "starts_at", status="published", ends_at=lambda t, v: v + HOUR)
_E_ENDS = make("apps.events.models.Event", "ends_at", status="published", starts_at=lambda t, v: v - HOUR)
_OUT_START = make("apps.maintenance.repairs.models_service.RoomOutage", "started_at", room=_room, ended_at=lambda t, v: None)
_OUT_BACK = make("apps.maintenance.repairs.models_service.RoomOutage", "expected_back_at", room=_room,
                 started_at=lambda t, v: v - 30 * DAY, ended_at=lambda t, v: None)


def _overdue(tenant, value):
    return loan(tenant, value, field="return_due_at")


def _local_date(value):
    return (value - EDGE).astimezone(NY).date()


def _grant(shift):
    def build(tenant, value):
        from apps.machines.models import MachineAccessGrant
        _kind, machine = new_machine(tenant.space, "dg")
        return fill(MachineAccessGrant, tenant.ctx, makerspace=tenant.space, member=new_user("dg"), machine=machine,
                    expires_at=value + shift)
    return build


def _schedule(tenant, value):
    from apps.maintenance.models import MaintenanceSchedule
    _kind, machine = new_machine(tenant.space, "ds")
    return fill(MaintenanceSchedule, tenant.ctx, machine=machine, is_active=True, trigger="days", interval_days=7,
                next_due=value.astimezone(NY).date())  # overdue from the midnight that starts this day


def _pass(tenant, value):
    from apps.makerspaces.models import GuestPass
    return fill(GuestPass, tenant.ctx, makerspace=tenant.space, kind="sponsored", holder=new_user("dp"), issuing_intent={"operation": "staff"},
                valid_from=value - HOUR, valid_until=value + HOUR, pass_date=_local_date(value))


def _count(result, item_key, area):
    if isinstance(result, dict) and "areas" in result:
        return sum(row["count"] for group in result["areas"] if group["key"] == area for row in group["items"] if row["key"] == item_key)
    if isinstance(result, list):
        return sum(row["count"] for row in result if row["key"] == item_key)
    return result[item_key] if isinstance(result, dict) else result


def _attention(area, item_key, build):
    def call(invoke, tenant, at, row):
        result = invoke(tenant.actor, tenant.space, area=area, now=at) if build else invoke(tenant.actor, tenant.space, at)
        return [row.pk] if _count(result, item_key, area) else []
    return call


def _counts(item_key):
    def call(invoke, tenant, at, row):
        return [row.pk] if _count(invoke(tenant.space, tenant.actor), item_key, "") else []
    return call


def _adapter(operation, call, checks):
    return liveness(operation, checks, call, flag=True, clock=_clock)


def _both(*adapters):
    def run(scenario, patch):
        for adapter in adapters:
            adapter(scenario, patch)
    return run


_WEEK, _THIRTY = -7 * DAY, -30 * DAY
_DAY_CHECKS = {
    "bookings": ("bookings_today", ((_B_ENDS, "live_gt", ZERO), (_B_STARTS, "due_lte", ZERO))),
    "events": ("events_today", ((_E_ENDS, "live_gt", ZERO), (_E_STARTS, "due_lte", ZERO))),
    "lending": ("overdue_loans", ((_overdue, "due_lt", ZERO),)),
    "machines": ("maintenance_overdue", ((_schedule, "due_lte", ZERO),)),
    "people": ("guest_passes_today", ((_pass, "live_gt", ZERO),)),
}
_EXTRA = {
    "bookings": ("room_outages_week", ((_OUT_START, "due_lt", _WEEK),)),
    "machines": ("machine_access_expiring", ((_grant(ZERO), "live_gte", ZERO), (_grant(ZERO), "due_lt", _THIRTY))),
}


def _area_adapter(operation, area, build):
    named = (_DAY_CHECKS[area], *([_EXTRA[area]] if area in _EXTRA else []))
    return _both(*(_adapter(operation, _attention(area, name, build), checks) for name, checks in named))


def _handover(name, checks):
    def call(invoke, tenant, at, row):
        return [row.pk] if invoke(tenant.actor, tenant.space)[name] else []
    return _adapter(key(_H, "handover_home"), call, checks)


_BOOKINGS, _EVENTS, _OUTAGES = key(_P, "_booking_counts"), key(_P, "_event_counts"), key(_P, "_room_outages_week")
_BUILD = key(_A, "build_attention")
CASES = {key(_A, area): _area_adapter(key(_A, area), area, False) for area in _DAY_CHECKS}
CASES[_BUILD] = _both(*(_area_adapter(_BUILD, area, True) for area in _DAY_CHECKS))
CASES[_BOOKINGS] = _both(
    _adapter(_BOOKINGS, _counts("today_bookings"), ((_B_ENDS, "live_gt", ZERO), (_B_STARTS, "due_lte", ZERO))),
    _adapter(_BOOKINGS, _counts("upcoming_bookings"), ((_B_ENDS, "live_gt", ZERO),)),
    _adapter(_BOOKINGS, _counts("room_outages_week"), ((_OUT_START, "due_lt", _WEEK),)))
CASES[_EVENTS] = _both(
    _adapter(_EVENTS, _counts("today_events"), ((_E_ENDS, "live_gt", ZERO), (_E_STARTS, "due_lte", ZERO))),
    _adapter(_EVENTS, _counts("upcoming_events"), ((_E_ENDS, "live_gt", ZERO),)))
CASES[_OUTAGES] = _adapter(_OUTAGES, lambda invoke, tenant, at, row: [row.pk] if invoke(tenant.space, tenant.actor) else [],
                           ((_OUT_START, "due_lt", _WEEK), (_OUT_BACK, "live_gt", ZERO)))
CASES[key(_H, "handover_home")] = _both(_handover("overdue", ((_overdue, "due_lt", ZERO),)),
                                         _handover("due_today", ((_overdue, "pulse", ZERO),)))
DATABASE_CASES = set(CASES)
