"""Lot A of the D04 missing register, shard 04: invitations, event notices, seat orders, holds and series."""
from datetime import timedelta
from decimal import Decimal
from types import SimpleNamespace as NS

from tests.census.round11_r40a_00_census_D04 import (
    EDGE, STEPS, ZERO, Rows, case_of, freeze, no_db, nothing, row, table,
)

DAY = timedelta(days=1)


def invitation(invoke, case, patch):
    from apps.events import invites as module, series_invites
    freeze(case, patch)
    patch.setattr(module, "code_digest", lambda *a: "d")
    patch.setattr(series_invites, "allowlisted_locked", lambda *a: None)
    event = NS(makerspace="own")
    member = NS(email="a@example.test", email_verified_at=case.now)
    for step, held in zip((*STEPS, None), (False, False, True, True)):
        expires = None if step is None else case.now + step
        invite = lambda space: row(1, event=event, makerspace=space, email_digest="d", revoked_at=None,
                                   uses=0, max_uses=1, expires_at=expires)
        table(patch, module.EventInvite, invite("own"))
        assert invoke(event, member) is held, (case.name, step)
        table(patch, module.EventInvite, invite("other"))
        assert invoke(event, member) is False


def outage_still_applies(invoke, case, patch):
    from apps.bookings import admission
    from apps.bookings.models import Booking
    from apps.events import linked_outage_notices as module
    from apps.events.models import Event
    from apps.maintenance.models import RoomOutage
    patch.setattr(module, "_on", lambda space: True)
    patch.setattr(module, "_version", lambda outage, event: "v")
    patch.setattr(admission, "room_outages_apply", lambda space: True)
    envelope = NS(source_id=1, makerspace_id=2, event=module.EVENT, revision="v",
                  context={"event_id": 1, "change": module.CHANGE, "booking_id": 3, "outage_id": 4})
    table(patch, Booking, row(3, space=NS(makerspace_id=2), space_id=8))
    table(patch, RoomOutage, row(4, room_id=8, ended_at=None, started_at=case.now))
    for step, live in zip(STEPS, (False, False, True)):
        event = row(1, makerspace_id=2, makerspace=None, status=Event.Status.PUBLISHED, ends_at=case.now + step)
        table(patch, Event, event)
        patch.setattr(module, "linked_event", lambda *a: event)
        assert invoke(envelope) is (event if live else None), (case.name, step)


def attendance_still_open(invoke, case, patch):
    from apps.events import notices_r2_l21a as module
    from apps.events.models import Event, EventAttendanceReply, EventRegistration
    from apps.makerspaces import platform
    freeze(case, patch)
    patch.setattr(module, "_live_row", lambda envelope, rows, key, owner: rows.first())
    patch.setattr(platform, "feature_enabled", lambda *a: True)
    registration = NS(status=EventRegistration.Status.REGISTERED, is_crew=False, member_id=1)
    for step, eligible in zip(STEPS, (False, False, True)):
        event = NS(status=Event.Status.PUBLISHED, ends_at=case.now + step, makerspace=None)
        table(patch, EventAttendanceReply, row(1, answer="", registration=registration, event=event))
        assert invoke("envelope") is eligible, (case.name, step)


def cancelled_now(invoke, case, patch):
    from apps.events import orders_give_back as module, orders_refunds
    freeze(case, patch)
    patch.setattr(module, "who_ended", lambda registration: "member")
    patch.setattr(module, "cancellation_shares", lambda charges, due, fraction: (charges, due))
    seen = []
    patch.setattr(orders_refunds, "policy_share",
                  lambda order, cost, **kw: seen.append(kw["cancelled_at"]) or (cost, {"band": "full"}))
    charge = NS(cost=Decimal("5"), payment=NS(currency="INR"))
    seat = NS(order="order")
    invoke(NS(cancelled_at=None), seat=seat, charges=[charge])
    invoke(NS(cancelled_at=case.now - EDGE), seat=seat, charges=[charge])
    assert seen == [case.now, case.now - EDGE], (case.name, seen)


def dues_up_to_release(invoke, case, patch):
    from apps.events import orders_refund_places as module, orders_returned
    from apps.payments import refund_case_dues
    from apps.payments.models import Refund, RefundCase
    when = case.now
    dues = [NS(created_at=when + step, pk=i) for i, step in enumerate(STEPS)]
    patch.setattr(refund_case_dues, "case_dues", lambda case_row, cases=None: dues)
    patch.setattr(orders_returned, "named_places", lambda payment: [])
    seen = []
    patch.setattr(orders_returned, "case_parts",
                  lambda then, **kw: seen.append([d.pk for d in then.event_order_dues.all()]) or [])
    patch.setattr(module, "name_places", nothing)

    class Order:
        seats = Rows()
    table(patch, module.EventOrder, row(1, makerspace_id=2, seats=Rows()))
    table(patch, Refund)
    table(patch, RefundCase)
    refund = NS(pk=9, amount=Decimal("1"), payment=NS(subject_id=1, makerspace_id=2, pk=3))
    invoke(refund, NS(pk=4, policy_snapshot={}), ({}, when), actor=None)
    assert seen == [[0, 1]], (case.name, seen)


def seats_to_seat(invoke, case, patch):
    from apps.events import orders_seating as module, tasks_sweeps
    from apps.makerspaces import scheduled_scope
    freeze(case, patch)
    patch.setattr(scheduled_scope, "live_space_ids", lambda module_key, *_rest: [1])
    patch.setattr(tasks_sweeps, "take_ids", lambda name, rows, limit: [r.pk for r in rows])
    published = module.Event.Status.PUBLISHED
    checked = case.now - module.RETRY_AFTER

    def seat(pk, ends, looked, state="unclaimed", space=1, problem="full"):
        status = {"unclaimed": module.EventOrderSeat.Status.UNCLAIMED,
                  "claimed": module.EventOrderSeat.Status.CLAIMED}[state]
        return row(pk, buyer_seat=True, seating_checked_at=looked, seating_problem=problem, status=status,
                   makerspace_id=space, event=NS(status=published, ends_at=ends),
                   order=NS(status=module.EventOrder.Status.PAID),
                   registration=NS(status=module._WAITING[0]) if state == "claimed" else None)
    later = case.now + DAY
    table(patch, module.EventOrderSeat,
          *[seat(i, later, checked + step) for i, step in enumerate(STEPS)],
          *[seat(10 + i, later, checked + step, "claimed") for i, step in enumerate(STEPS)],
          # an ended event is never tried again, only marked over while its problem is not final
          *[seat(20 + i, case.now + step, None, problem="") for i, step in enumerate(STEPS)],
          *[seat(30 + i, case.now + step, checked, problem="already_registered") for i, step in enumerate(STEPS)],
          seat(40, later, None, space=2))
    got = sorted(invoke(50))
    assert got == [0, 1, 10, 11, 20, 21, 22, 30, 31], (case.name, got)


def retried_seat(invoke, case, patch):
    from apps.accounts.models import User
    from apps.events import orders_seating as module
    freeze(case, patch)
    status = module.Event.Status.PUBLISHED
    table(patch, module.EventOrderSeat, row(1, event_id=2, order=NS(buyer_id=3), status="unclaimed"))
    table(patch, User, row(3))
    patch.setattr(module, "_keep_reason", lambda event, **kw: kw["problem"])
    patch.setattr(module, "_retry", lambda event, **kw: "tried")
    for step, got in zip(STEPS, ("closed", "closed", "tried")):
        table(patch, module.Event, row(2, status=status, ends_at=case.now + step))
        assert invoke(1) == got, (case.name, step)


def reminded_events(invoke, case, patch):
    from apps.accounts import rbac
    from apps.events import member_history, reminders as module
    freeze(case, patch)
    seen = []
    patch.setattr(member_history, "reach_hosts", lambda pk, **lookups: seen.append((pk, lookups["event__starts_at__gt"])))
    patch.setattr(rbac, "scope_for_scheduled_work", lambda rows, field='makerspace_id', **_more: Rows())
    invoke(NS(pk=7))
    assert seen == [(7, case.now)], (case.name, seen)


def _hold(case, patch, module, step):
    from apps.events import orders_settlement
    order = row(1, status=module.EventOrder.Status.PENDING, makerspace_id=2, makerspace=NS(pk=2), closed_at=None)
    hold = row(5, order=order, released_at=None, expires_at=case.now + step)
    other = row(6, order=NS(pk=9), released_at=None, expires_at=case.now - DAY)
    table(patch, module.EventCheckoutHold, hold, other)
    table(patch, module.EventOrder, order)
    patch.setattr(orders_settlement, "order_payment", lambda order, locked=False: None)
    return order, hold


def rail_closed(invoke, case, patch):
    from apps.events import orders_settlement, reminders_payments as module
    from apps.payments.models import Payment
    from apps.payments import reconciliation_rail
    from apps.tenant_migration import gate_runtime
    freeze(case, patch)
    patch.setattr(gate_runtime, "assert_write_allowed", nothing)
    patch.setattr(reconciliation_rail, "close_rail_unlocked", lambda payment, **_more: "closed")
    for step, closed in zip(STEPS, (True, True, False)):
        order, _ = _hold(case, patch, module, step)
        patch.setattr(orders_settlement, "order_payment", lambda o, **_more: NS(status=Payment.Status.PENDING))
        assert invoke(order) == ("closed" if closed else None), (case.name, step)


def hold_expired(invoke, case, patch):
    from apps.events import notices_r2_l6, orders_codes, orders_settlement, reminders_payments as module
    freeze(case, patch)
    no_db(patch)
    released = []
    patch.setattr(orders_settlement, "release_hold", lambda hold, reason: released.append(hold.pk))
    patch.setattr(orders_codes, "release_order_uses", nothing)
    patch.setattr(notices_r2_l6, "order_notice", nothing)
    patch.setattr(module, "record", nothing)
    for step, expired in zip(STEPS, (True, True, False)):
        released.clear()
        order, _ = _hold(case, patch, module, step)
        assert invoke(1, None, None) is order
        assert released == ([5] if expired else []), (case.name, step)
        assert order.closed_at == (case.now if expired else None)


def future_occurrences(invoke, case, patch):
    freeze(case, patch)
    rows = Rows(*[row(i, status="published", starts_at=case.now + step) for i, step in enumerate(STEPS)],
                row(7, status="cancelled", starts_at=case.now + DAY))
    assert [r.pk for r in invoke(None, NS(occurrences=rows))] == [1, 2], case.name


def next_occurrence(invoke, case, patch):
    freeze(case, patch)
    for step, expected in zip(STEPS, (False, True, True)):
        rows = Rows(row(1, status="published", starts_at=case.now + step, timezone_name="UTC"))
        got = invoke(None, NS(series=NS(occurrences=rows)))
        assert got == ((case.now + step, "UTC") if expected else (None, None)), (case.name, step)


def materialised(invoke, case, patch):
    from apps.events import services_series_collaboration as module, services_series_templates as templates
    seen = []
    patch.setattr(templates, "pending_occurrences", lambda series, now: seen.append(now) or [1])
    series = NS(status=module.EventSeries.Status.DRAFT)
    assert invoke(series, {3}, now=case.now) == {3} and seen == [case.now], case.name
    assert invoke(series, {3}, now=None) == set() and seen == [case.now]


def materialisation_lock(invoke, case, patch):
    from contextlib import nullcontext
    from apps.events import services_series_collaboration as module
    seen = []
    patch.setattr(module, "accepted_series_tenant_ids", lambda pk: {3})
    patch.setattr(module, "materialization_writes", lambda series, partners, now: seen.append(now) or set())
    patch.setattr(module, "tenant_roles", nothing)
    patch.setattr(module, "makerspace_write_boundary", lambda *a, **k: nullcontext())
    patch.setattr(module, "lock_domain_parent", lambda hosts, rows, **kw: rows)
    table(patch, module.EventSeries, row(1, makerspace_id=2))
    with invoke(1, 2, now=case.now) as series:
        assert series.pk == 1
    assert seen == [case.now, case.now], (case.name, seen)


def edit_instant(invoke, case, patch):
    from apps.events import services_series_update as module
    freeze(case, patch)
    seen = []
    patch.setattr(module, "_prepare_edit", lambda *a: ({"title": "t"}, True))
    patch.setattr(module, "_validate", nothing)
    patch.setattr(module, "accepted_series_tenant_ids", lambda pk: set())
    patch.setattr(module, "_future_occurrences", lambda series, since: seen.append(since) or NS(
        filter=lambda **kw: NS(filter=lambda **more: NS(distinct=lambda: []))))
    patch.setattr(module, "materialization_writes", lambda series, partners, now: seen.append(now) or set())
    for given, since in ((None, case.now), (case.now - EDGE, case.now - EDGE)):
        seen.clear()
        invoke(NS(pk=1, revision=1), {"actor": None, "effective_from": given})
        assert seen == [since, case.now], (case.name, seen)


CASES = dict((
    case_of("events.invites", "holds_invitation", invitation),
    case_of("events.linked_outage_notices", "_live", outage_still_applies),
    case_of("events.notices_r2_l21a", "attendance_eligible", attendance_still_open),
    case_of("events.orders_give_back", "still_owed", cancelled_now),
    case_of("events.orders_refund_places", "name_from_case", dues_up_to_release),
    case_of("events.orders_seating", "due_seats", seats_to_seat),
    case_of("events.orders_seating", "retry_seat", retried_seat),
    case_of("events.reminders", "_registrations", reminded_events),
    case_of("events.reminders_payments", "_close_expired_rail", rail_closed),
    case_of("events.reminders_payments", "_expire_locked", hold_expired),
    case_of("events.serializers_series", "EventSeriesSummarySerializer._future_occurrences", future_occurrences),
    case_of("events.serializers_series_collaboration", "SeriesCollaborationInboxSerializer._next_occurrence",
            next_occurrence),
    case_of("events.services_series_collaboration", "materialization_writes", materialised),
    case_of("events.services_series_collaboration", "lock_series_for_materialization", materialisation_lock),
    case_of("events.services_series_update", "_edit_writes", edit_instant),
))
