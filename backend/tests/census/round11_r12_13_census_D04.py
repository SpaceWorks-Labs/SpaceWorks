"""Round 12 shard 13 (decisions 832, 898): planned-consumable look-ahead - bookings / events that carry a consumable plan inside ``[now, until]``.

``consumable_shortages._upcoming_events`` / ``_upcoming_bookings`` take ``now`` and ``until`` as arguments (the caller adds an ELAPSED ``WINDOW_DAYS``): a subject counts while
``ends_at >= now`` (inclusive: a subject that ends AT ``now`` still counts) and ``starts_at <= until`` (inclusive). Each stored instant sits at the scenario day's END and the probe
clocks are ``end - 1us``, ``end``, ``end + 1us`` (a fresh tenant per check; the subject carries an active consumable plan context):

* end check: ``now = at``, ``until`` far ahead, the subject ends at ``end``
* start check: ``until = at``, ``now`` far behind, the subject starts at ``end``
"""
from datetime import timedelta
from uuid import uuid4

from tests.census.round11_mk_world_census_D04 import fill
from tests.census.round11_r5_world_census_D04 import liveness, make
from tests.census.round11_r8_world_census_D04 import ZERO
from tests.census.scenarios_census_D04 import key

HOUR, DAY = timedelta(hours=1), timedelta(days=1)


def _room(tenant, value):
    from apps.bookings.models import BookableSpace
    return BookableSpace.objects.create(makerspace=tenant.space, name="Room " + uuid4().hex[:6])


_WHO = {"space": _room, "name": lambda t, v: "Census", "email": lambda t, v: "census@example.test"}
_B_END = make("apps.bookings.models.Booking", "ends_at", status="confirmed", starts_at=lambda t, v: v - HOUR, **_WHO)
_B_START = make("apps.bookings.models.Booking", "starts_at", status="confirmed", ends_at=lambda t, v: v + 400 * DAY, **_WHO)
_E_END = make("apps.events.models.Event", "ends_at", status="published", starts_at=lambda t, v: v - HOUR)
_E_START = make("apps.events.models.Event", "starts_at", status="published", ends_at=lambda t, v: v + 400 * DAY)


def _with_plan(maker, model_path, link):
    def build(tenant, value):
        from importlib import import_module
        module, _, name = model_path.rpartition(".")
        subject = maker(tenant, value)
        fill(getattr(import_module(module), name), tenant.ctx, makerspace=tenant.space, active=True, **{link: subject})
        return subject
    return build


_BC, _EC = "apps.bookings.models_consumable_plan_context.BookingConsumablePlanContext", "apps.events.models_consumable_plan_context.EventConsumablePlanContext"


def _by_end(invoke, tenant, at, row):
    return invoke(tenant.space, at, at + 400 * DAY)


def _by_start(invoke, tenant, at, row):
    return invoke(tenant.space, at - 400 * DAY, at)


def _both(*adapters):
    def run(scenario, patch):
        for adapter in adapters:
            adapter(scenario, patch)
    return run


_C = "operations.consumable_shortages"
_UE, _UB = key(_C, "_upcoming_events"), key(_C, "_upcoming_bookings")
CASES = {
    _UE: _both(liveness(_UE, ((_with_plan(_E_END, _EC, "event"), "live_gte", ZERO),), _by_end),
               liveness(_UE, ((_with_plan(_E_START, _EC, "event"), "due_lte", ZERO),), _by_start)),
    _UB: _both(liveness(_UB, ((_with_plan(_B_END, _BC, "booking"), "live_gte", ZERO),), _by_end),
               liveness(_UB, ((_with_plan(_B_START, _BC, "booking"), "due_lte", ZERO),), _by_start)),
}
DATABASE_CASES = set(CASES)
