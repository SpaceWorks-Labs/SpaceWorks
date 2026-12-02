"""Round 11 lane qz (decision 760), shape "event listed until its end": ``Event.ends_at`` against ``now``.

Contract: an event is upcoming strictly BEFORE ``ends_at`` (``ends_at > now``; at the instant it has ended), so
the pickup list, the staff offer list, the public offer page and the "needs staff confirmation" flag all flip at
the one stored instant (the New York day end here), never at a local midnight. A foreign space's event never
changes the answer.
"""
from types import SimpleNamespace as NS
from datetime import timedelta
from uuid import uuid4

from tests.census.adapters.d04_probes import Entry, register
from tests.census.adapters.d04_world import seed_world

OK, NO = "ok", "refused"
LIVE_THEN_ENDED = (OK, NO, NO)


def shop_space_with_events(label):
    from tests.shop.helpers import shop_space, switch
    space = shop_space(f"qz-{label}-{uuid4().hex[:8]}")
    return switch(space, "shop.event_pickup", modules=("events",))


def make_event(space, end, **values):
    from apps.events.models import Event
    defaults = dict(title="Census event", status=Event.Status.PUBLISHED, is_public=True,
                    page_state=Event.PageState.LIVE, listing=Event.Listing.LISTED)
    return Event.objects.create(makerspace=space, starts_at=end - timedelta(hours=3), ends_at=end,
                                **{**defaults, **values})


def prepare(case):
    end = case.bounds[1]
    space, other = shop_space_with_events("shop"), shop_space_with_events("other")
    event = make_event(space, end)
    make_event(other, end + timedelta(days=1), title="Foreign event")
    return NS(case=case, end=end, space=space, event=event, actor=seed_world(case.now).actor)


def nothing(ctx):
    """The rows never change between probes (the clock alone moves), so there is nothing to reset."""


def staff_events(invoke, ctx, at):
    ids = list(invoke(ctx.space, ctx.actor).values_list("pk", flat=True))
    return "refused" if ctx.event.pk not in ids else ids


def pickup_events(invoke, ctx, at):
    ids = [row["id"] for row in invoke(ctx.space)]
    assert not ids or ids == [ctx.event.pk], at  # another space's event never leaks in
    return "refused" if not ids else ids


def public_offers(invoke, ctx, at):
    from apps.shop.errors import ShopRefused
    try:
        page = invoke(ctx.space, ctx.event.public_token)
    except ShopRefused as error:
        assert error.code == "not_found"
        return "refused"
    assert page["event"]["id"] == ctx.event.pk
    return page


def pickup_order(case):
    from apps.shop.models import ShopOrder
    ctx = prepare(case)
    ctx.order = ShopOrder.objects.create(makerspace=ctx.space, currency="INR", pickup_code=uuid4().hex[:8].upper(),
                                         status=ShopOrder.Status.PAID, pickup_at=ShopOrder.Pickup.EVENT,
                                         pickup_event=ctx.event)
    return ctx


def needs_confirmation(invoke, ctx, at):
    # True means "the event is over, staff must confirm the pickup": the polarity is the reverse of "listed".
    return "refused" if invoke(type(ctx.order).objects.select_related("pickup_event", "makerspace").get(
        pk=ctx.order.pk)) is False else "needs"


def table():
    return (
        Entry("shop.event_offers", "_staff_events", prepare, nothing, staff_events, LIVE_THEN_ENDED, (),
              refused_value="refused"),
        Entry("shop.public", "pickup_events", prepare, nothing, pickup_events, LIVE_THEN_ENDED, (),
              refused_value="refused"),
        Entry("shop.event_offers", "public_offers", prepare, nothing, public_offers, LIVE_THEN_ENDED, (),
              refused_value="refused"),
        Entry("shop.pickup_status", "pickup_requires_staff_confirmation", pickup_order, nothing, needs_confirmation,
              (NO, OK, OK), (), refused_value="refused"),
    )


CASES, DATABASE_CASES = register(table())
