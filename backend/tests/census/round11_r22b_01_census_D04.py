"""Round 22B shard 01 (decisions 627, 760): operations report builders over a stored-instant / overlap window.

Every row is the ``window_case`` differential of ``round11_r22b_world_census_D04``: one persisted row at ``start-1us, start,
end-1us, end`` of the New York scenario day, the real builder run before / after, the stranger tenant never leaking.

* shop sales / summary        ``ShopOrder.paid_at`` in ``[start, end)``
* event attendance            ``Event.starts_at`` in ``[start, end)``
* booking utilization         a booking counts while ``ends_at > start`` and ``starts_at < end`` (overlap)
* card issuance               the public-check day counter, the covered LOCAL dates ``[first, end_day)``
"""
from uuid import uuid4

from tests.census.round11_r22b_world_census_D04 import (
    ENDS_AFTER, HALF_OPEN, HOUR, STARTS_BEFORE, fill, local_day, window_case)
from tests.census.scenarios_census_D04 import key


def order(tenant, at, i):
    from apps.shop.models import ShopOrder
    return fill(ShopOrder, tenant.ctx, makerspace=tenant.space, status="paid", channel="online", currency="usd", paid_at=at,
                pickup_code=uuid4().hex[:12])


def event(tenant, at, i):
    from apps.events.models import Event
    return fill(Event, tenant.ctx, makerspace=tenant.space, title="Census event", starts_at=at, ends_at=at + HOUR,
                is_public=True, status="published")


def rooms(tenant):
    from apps.bookings.models import BookableSpace
    tenant.rooms = [BookableSpace.objects.create(makerspace=tenant.space, name=f"Census room {n}", created_by=tenant.actor)
                    for n in range(4)]


def _booking(tenant, i, starts, ends):
    from apps.bookings.models import Booking
    return Booking.objects.create(space=tenant.rooms[i], member=tenant.actor, name="Census", email="census@example.test",
                                  phone="1", starts_at=starts, ends_at=ends)


def booking_starts(tenant, at, i):
    return _booking(tenant, i, at, at + HOUR)


def booking_ends(tenant, at, i):
    return _booking(tenant, i, at - HOUR, at)


def check_day(tenant, at, i):
    from apps.card_designs.models_holders import CardVerifyCheckDay
    # end-1us shares the day of start: the counter moves (one row per day), which is what changes the report
    return CardVerifyCheckDay.objects.update_or_create(makerspace=tenant.space, day=local_day(at), defaults={"count": i + 1})[0]


def by_range(function):
    return lambda invoke, tenant, window: invoke(tenant.space.pk, date_range=window)


def shop_summary(invoke, tenant, window):
    from apps.operations.reports_shop import shop_summary as summary

    return summary(tenant.space, *window)


def _case(module, name, call, makers, **options):
    operation = key(module, name)
    return operation, window_case(operation, call, makers, **options)


CASES = dict([
    _case("operations.reports_shop", "build_shop_sales", by_range(None), ((order, HALF_OPEN),)),
    _case("operations.reports_shop", "_currency_summary", shop_summary, ((order, HALF_OPEN),)),
    _case("operations.reports_events", "build_event_attendance", by_range(None), ((event, HALF_OPEN),)),
    _case("operations.reports_bookings", "build_booking_utilization", by_range(None),
          ((booking_starts, STARTS_BEFORE), (booking_ends, ENDS_AFTER)), setup=rooms),
    _case("operations.reports_cards", "build_card_issuance", by_range(None), ((check_day, HALF_OPEN),), calendar=True),
])
DATABASE_CASES = set(CASES)
