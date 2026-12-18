"""Round 12 shard 07 (decisions 832, 898): account-deletion blockers, device activity day and event short-link visit window.

* ``account_deletion_blockers.collect``  an upcoming booking / event registration blocks account deletion while ``ends_at > now`` (strict: a booking that ends AT the instant no longer blocks)
* ``device_activity.record_device_activity``  the activity day is the space's LOCAL date: at ``end - 1us`` it is the scenario day, AT ``end`` the next one (never the UTC date)
* ``short_links.visits``  the series ends on the LOCAL today (a visit day one day ahead enters at local midnight) and starts ``days - 1`` local days earlier (a day 29 days back
  falls out exactly at local midnight)
"""
from datetime import timedelta
from uuid import uuid4
from zoneinfo import ZoneInfo

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_mk_world_census_D04 import fill, freeze_module, mk_world
from tests.census.round11_r5_world_census_D04 import freeze, liveness, make, tenants
from tests.census.round11_r8_world_census_D04 import ZERO
from tests.census.scenarios_census_D04 import EDGE, key

HOUR, DAY = timedelta(hours=1), timedelta(days=1)
NY = ZoneInfo("America/New_York")


def _room(tenant, value):
    from apps.bookings.models import BookableSpace
    return BookableSpace.objects.create(makerspace=tenant.space, name="Room " + uuid4().hex[:6])


_BOOKING = make("apps.bookings.models.Booking", "ends_at", status="confirmed", space=_room, name=lambda t, v: "Census",
                email=lambda t, v: "census@example.test", member=lambda t, v: t.member, starts_at=lambda t, v: v - HOUR)
_EVENT = make("apps.events.models.Event", "ends_at", status="published", starts_at=lambda t, v: v - HOUR)


def _registration(tenant, value):
    from apps.events.models import EventRegistration
    return fill(EventRegistration, tenant.ctx, event=_EVENT(tenant, value), member=tenant.member, status="registered")


def _collect(code):
    def call(invoke, tenant, at, row):
        return [row.pk] if any(entry["code"] == code for entry in invoke(tenant.member, now=at)) else []
    return call


def _both(*adapters):
    def run(scenario, patch):
        for adapter in adapters:
            adapter(scenario, patch)
    return run


def _local_date(value):
    return (value - EDGE).astimezone(NY).date()


def _visit_day(offset):
    def build(tenant, value):
        from apps.events.models import EventShortLinkVisitDay
        event = _EVENT(tenant, value)
        return fill(EventShortLinkVisitDay, tenant.ctx, event=event, makerspace=tenant.space, day=_local_date(value) - offset * DAY, count=1)
    return build


def _visits(invoke, tenant, at, row):
    series = invoke(row.event, days=30)
    return [row.pk] if series[-1]["count"] or any(entry["count"] for entry in series) else []


def _clock(patch, at):
    from apps.makerspaces import local_time
    freeze(patch, at)
    freeze_module(patch, local_time, at)


def device_activity(invoke, case, patch):
    from apps.accounts.models import DeviceActivityDay
    from tests.accounts.account_factories import device_grant
    from apps.makerspaces.models import MakerspaceMembership
    from apps.makerspaces import local_time
    end = case.bounds[1]
    for shift, day in ((-EDGE, case.date), (timedelta(0), case.date + DAY)):
        own = tenants(mk_world(case))[0]
        membership = MakerspaceMembership.objects.get(user=own.member, makerspace=own.space)
        grant = device_grant(own.member)
        freeze(patch, end + shift)
        freeze_module(patch, local_time, end + shift)
        invoke(grant, membership)
        assert DeviceActivityDay.objects.get(grant=grant, makerspace=own.space).local_day == day, (case.name, shift)


_D, _V, _S = "accounts.account_deletion_blockers", "accounts.device_activity", "events.short_links"
CASES = {
    key(_D, "collect"): _both(
        liveness(key(_D, "collect"), ((_BOOKING, "live_gt", ZERO),), _collect("upcoming_bookings"), flag=True, scoped=False),
        liveness(key(_D, "collect"), ((_registration, "live_gt", ZERO),), _collect("upcoming_registrations"), flag=True, scoped=False)),
    key(_V, "record_device_activity"): callable_case(key(_V, "record_device_activity"), device_activity),
    key(_S, "visits"): _both(
        liveness(key(_S, "visits"), ((_visit_day(-1), "due_lte", ZERO),), _visits, flag=True, scoped=False, clock=_clock),
        liveness(key(_S, "visits"), ((_visit_day(29), "live_gt", ZERO),), _visits, flag=True, scoped=False, clock=_clock)),
}
DATABASE_CASES = set(CASES)
