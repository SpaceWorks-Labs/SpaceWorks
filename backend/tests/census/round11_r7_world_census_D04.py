"""Round 11 round-7 (``r7``) shared world for the EVENT ORDER family: one builder, many rows (decision 760).

Shape: a row's liveness is decided by a stored absolute instant compared with ``now`` - the checkout hold's
``expires_at`` (``> now`` = the seats are still held), a registration's ``pay_by`` (``<= now`` = overdue) or an order's
``created_at`` plus the reminder delay. The boundary scenarios are the ones of ``round11_r5_world_census_D04.liveness``
(the instant is the scenario day's END in New York: DST spring/fall, month end, leap end, year end; the clock sits at
``end - 1us``, ``end``, ``end + 1us``), so the builders below only have to MAKE the minimal persisted chain:

    event -> order (pending / paid) -> hold (live, unreleased) -> line (ticket / addon / pass)

``event`` / ``order`` / ``hold`` / ``line`` take a tenant (``round11_r5_world_census_D04.tenants``) and return rows; every
maker hands its row to ``liveness`` unchanged, and the ``call`` of a shape names which row column the function filters on.
"""
from datetime import timedelta
from uuid import uuid4

from django.utils import timezone

from tests.census.round11_mk_world_census_D04 import fill
from tests.census.round11_r5_world_census_D04 import MODES

# two more contracts for the same builder: a row the function must NEVER (or ALWAYS) report at any of the three clocks
MODES.setdefault("never", (False, False, False))
MODES.setdefault("always", (True, True, True))


def event(tenant, at, **extra):
    """A published event that starts a day after ``at`` (so nothing about the event itself is at a boundary)."""
    from apps.events.models import Event
    values = {"starts_at": at + timedelta(days=1), "ends_at": at + timedelta(days=1, hours=2), "status": "published",
              "title": "census-" + uuid4().hex[:8], "slug": "census-" + uuid4().hex[:12]}
    values.update(extra)
    columns = {f.name for f in Event._meta.concrete_fields}
    return fill(Event, tenant.ctx, **{k: v for k, v in values.items() if k in columns})


def order(tenant, status="pending", **extra):
    from apps.events.models import EventOrder
    values = {"status": status, "currency": "USD", "buyer": tenant.actor, "makerspace": tenant.space}
    values.update(extra)
    if "event" not in values and "series" not in values:
        values["event"] = event(tenant, timezone.now())
    return fill(EventOrder, tenant.ctx, **values)


def hold(tenant, expires_at, *, released=False, status="pending", hold_event=None, **order_extra):
    """An unreleased checkout hold expiring at ``expires_at`` on a pending order (the live-seat shape)."""
    from apps.events.models import EventCheckoutHold
    parent = order(tenant, status, **order_extra)
    shape = {"released_at": expires_at, "release_reason": "expired"} if released else {}
    return fill(EventCheckoutHold, tenant.ctx, order=parent, event=hold_event or parent.event, makerspace=tenant.space, seats=1,
                expires_at=expires_at, **shape)


def line(tenant, expires_at, kind, **owner):
    """A line of ``kind`` ('ticket' / 'addon' / 'pass') on a pending order held until ``expires_at``."""
    from apps.events.models import EventOrderLine
    parent = hold(tenant, expires_at, hold_event=owner.pop("hold_event", None), **owner.pop("order", {})).order
    values = {"order": parent, "kind": kind, "label": "census", "quantity": 2, "seats_per_unit": 1,
              "unit_amount": 0, "line_total": 0}
    values.update(owner)
    return fill(EventOrderLine, tenant.ctx, **values)


def ticket_type(tenant, parent_event, **extra):
    from apps.events.models import EventTicketType
    return fill(EventTicketType, tenant.ctx, event=parent_event, name="census", **extra)


def addon(tenant, parent_event):
    from apps.events.models import EventAddon
    return fill(EventAddon, tenant.ctx, event=parent_event, name="census", amount=0)


def series(tenant):
    from apps.events.models import EventSeries
    return fill(EventSeries, tenant.ctx, title="census-" + uuid4().hex[:8], duration_minutes=60,
                recurrence_timezone="America/New_York")


def paid_line(tenant, kind, **owner):
    """A line on a PAID order: sold for good, whatever any checkout hold says."""
    from apps.events.models import EventOrderLine
    parent = order(tenant, "paid", **owner.pop("order", {}))
    values = {"order": parent, "kind": kind, "label": "census", "quantity": 2, "seats_per_unit": 1,
              "unit_amount": 0, "line_total": 0}
    values.update(owner)
    return fill(EventOrderLine, tenant.ctx, **values)


REMINDER_LAG = timedelta(hours=24)  # ``reminders_payments.REMINDER_AFTER`` - the order must be 24 h old


def addon_line(tenant, value):
    parent = event(tenant, value)
    return line(tenant, value, "addon", addon=addon(tenant, parent), order={"event": parent})


def paid_addon(tenant, value):
    parent = event(tenant, value)
    return paid_line(tenant, "addon", addon=addon(tenant, parent), order={"event": parent})


def _pass_owner(tenant, value):
    from apps.events.models import EventPassType
    parent_series = series(tenant)
    return fill(EventPassType, tenant.ctx, series=parent_series, name="census"), parent_series


def pass_line(tenant, value):
    kind, parent_series = _pass_owner(tenant, value)
    return line(tenant, value, "pass", pass_type=kind, hold_event=event(tenant, value, series=parent_series, series_occurrence_key=uuid4().hex[:24], series_revision=1),
                order={"event": None, "series": parent_series, "kind": "pass"})


def paid_pass(tenant, value):
    kind, parent_series = _pass_owner(tenant, value)
    return paid_line(tenant, "pass", pass_type=kind, order={"event": None, "series": parent_series, "kind": "pass"})


def ticket_line(tenant, value):
    parent = event(tenant, value)
    return line(tenant, value, "ticket", ticket_type=ticket_type(tenant, parent), order={"event": parent})


def paid_ticket(tenant, value):
    parent = event(tenant, value)
    return paid_line(tenant, "ticket", ticket_type=ticket_type(tenant, parent), order={"event": parent})


def held_seat_call(invoke, tenant, at, row):
    """Held seats of the event, counted both for the whole event and for the line's own ticket type (they must agree)."""
    parent = row.order.event
    whole, typed = invoke(parent), invoke(parent, row.ticket_type)
    return whole if whole == typed else 0
