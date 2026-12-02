"""Round 25 shard 01 (decisions 627, 760): ticket-order seats on the CX world (``round11_r23_world_cx.cx_world``), New York space, real functions, the mail dispatch is the only double.

* ``orders_attendees._chase``      a seat is reminded again only once ``last (reminded_at or invited_at) <= now - 24 ELAPSED hours`` (inclusive at the edge)
* ``orders_attendees.send_invite`` ``invited_at`` is stamped once (first send), ``reminded_at = now`` only for a chase
* ``orders_refunds.seat_cancelled`` ``voided_at = now`` (a pending order opens no due)
"""
from datetime import timedelta

from tests.events.admitted_setup_r41_cx11a import admitted
from tests.census.round11_r23_world_cx_census_D04 import DAY, cx_world, freeze, probes
from tests.census.scenarios_census_D04 import key

HOUR = timedelta(hours=1)
_E = "events."


def _seat(w, *, status="paid", invited=None, reminded=None, registration=None):
    from apps.events.models import EventOrder, EventOrderLine, EventOrderSeat
    buyer = w.rows["membership"].user
    order = EventOrder.objects.create(makerspace=w.space, event=w.event, buyer=buyer, status=status, currency="USD")
    line = EventOrderLine.objects.create(order=order, kind="ticket", label="Census", quantity=1, seats_per_unit=1, unit_amount=0, line_total=0)
    return EventOrderSeat.objects.create(makerspace=w.space, event=w.event, order=order, line=line, attendee_email="guest@example.test",
                                         invited_at=invited, reminded_at=reminded, registration=registration)


def _mail(patch):
    sent = []
    patch.setattr("apps.integrations.dispatch.dispatch_email", lambda **kwargs: sent.append(kwargs))
    return sent


def chase(scenario, patch):
    from apps.events.models import EventOrderSeat
    from apps.events.orders_attendees import CHASE_COOLDOWN, _chase
    assert CHASE_COOLDOWN == timedelta(hours=24)
    with cx_world(scenario, patch, plain=True) as w:
        sent = _mail(patch)
        for first in ("invited", "reminded"):
            seat = _seat(w, invited=w.end - DAY - 5 * DAY if first == "reminded" else w.end - DAY, reminded=w.end - DAY if first == "reminded" else None)
            for at, expected in zip(probes(scenario)[1], (0, 1, 1), strict=True):
                EventOrderSeat.objects.filter(pk=seat.pk).update(reminded_at=w.end - DAY if first == "reminded" else None, invited_at=seat.invited_at)
                before = len(sent)
                freeze(patch, at)
                with admitted(w.event, w.actor, command="orders_attendees.chase", permission="manage_registrations"):
                    assert _chase(seat.order, member=w.actor) == expected, (scenario.name, first, at)
                assert len(sent) - before == expected, (scenario.name, first, at)
                with admitted(w.event, w.actor, command="orders_attendees.chase", permission="manage_registrations"):
                    assert (EventOrderSeat.objects.get(pk=seat.pk).reminded_at == at) is bool(expected), (scenario.name, first, at)


def invite(scenario, patch):
    from apps.events.models import EventOrderSeat
    from apps.events.orders_attendees import send_invite
    with cx_world(scenario, patch, plain=True) as w:
        _mail(patch)
        seat = _seat(w)
        gate = admitted(w.event, w.actor, command="orders_attendees.chase", permission="manage_registrations")
        gate.__enter__()
        first, second = w.end, w.end + 2 * HOUR
        freeze(patch, first)
        assert send_invite(EventOrderSeat.objects.get(pk=seat.pk), actor=w.actor) is True
        row = EventOrderSeat.objects.get(pk=seat.pk)
        assert (row.invited_at, row.reminded_at) == (first, None), scenario.name
        freeze(patch, second)
        assert send_invite(row, actor=w.actor, chase=True) is True
        row = EventOrderSeat.objects.get(pk=seat.pk)
        assert (row.invited_at, row.reminded_at) == (first, second), scenario.name  # invited_at is never moved by a reminder
        EventOrderSeat.objects.filter(pk=seat.pk).update(status="void")
        assert send_invite(EventOrderSeat.objects.get(pk=seat.pk), actor=w.actor) is False  # a void seat is never mailed
        gate.__exit__(None, None, None)


def seat_cancelled(scenario, patch):
    from apps.events.models import EventOrderSeat
    from apps.events.orders_refunds import seat_cancelled as run
    with cx_world(scenario, patch) as w:
        seat = _seat(w, status="pending", registration=w.rows["registration"])
        freeze(patch, w.end)
        assert run(w.rows["registration"], actor=w.actor) is None
        row = EventOrderSeat.objects.get(pk=seat.pk)
        assert (row.status, row.voided_at) == ("void", w.end), scenario.name
        freeze(patch, w.end + HOUR)
        assert run(w.rows["registration"], actor=w.actor) is None  # a void seat is not voided again
        assert EventOrderSeat.objects.get(pk=seat.pk).voided_at == w.end, scenario.name


CASES = {
    key(_E + "orders_attendees", "_chase"): chase,
    key(_E + "orders_attendees", "send_invite"): invite,
    key(_E + "orders_refunds", "seat_cancelled"): seat_cancelled,
}
DATABASE_CASES = set(CASES)
