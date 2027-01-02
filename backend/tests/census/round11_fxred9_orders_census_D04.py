"""Ticket settlement and paid membership admission at a frozen clock."""
from datetime import timedelta
from decimal import Decimal
from types import SimpleNamespace as NS
from unittest.mock import Mock

from django.db import transaction

from tests.census.adapters.d04_callables import callable_case
from tests.census.adapters.d04_world import seed_world
from tests.census.round11_mk_world_census_D04 import mk_world
from tests.census.round11_r33c_09_census_D04 import subject_request
from tests.census.round11_r5_world_census_D04 import freeze
from tests.census.scenarios_census_D04 import EDGE, key


def orders_world(case):
    from apps.events.models import Event

    world, end = seed_world(case.now), case.bounds[1]
    event = Event.objects.create(makerspace=world.space, title="Tickets", status="published", starts_at=end + timedelta(days=1),
                                 ends_at=end + timedelta(days=1, hours=1))
    return world, event, end


def settle(invoke, case, patch):
    from apps.audit.models import AuditLog
    from apps.events import notices_r2_l6, orders_settlement
    from apps.events.models import EventCheckoutHold, EventOrder

    world, event, end = orders_world(case)
    seating, notice = Mock(), Mock()
    patch.setattr(orders_settlement, "seat_people", seating)
    patch.setattr(notices_r2_l6, "order_notice", notice)
    for at in (end - EDGE, end, end + EDGE):
        order = EventOrder.objects.create(makerspace=world.space, event=event, buyer=world.actor, currency="usd")
        hold = EventCheckoutHold.objects.create(makerspace=world.space, event=event, order=order, expires_at=end, seats=1)
        freeze(patch, at)
        seating.reset_mock()
        notice.reset_mock()
        with transaction.atomic():
            assert invoke(order, actor=world.actor).pk == order.pk
            assert invoke(order, actor=world.actor).pk == order.pk
        order.refresh_from_db()
        hold.refresh_from_db()
        assert (order.status, order.paid_at, hold.released_at, hold.release_reason) == ("paid", at, at, "paid")
        seating.assert_called_once_with(order, actor=world.actor, payment=None)
        notice.assert_called_once_with(order, "order_confirmed")
        assert AuditLog.objects.filter(makerspace=world.space, target_id=str(order.pk), action="event.order_paid").count() == 1


def void_duplicate(invoke, case, patch):
    from apps.events.models import EventOrder, EventOrderDue, EventOrderLine, EventOrderSeat
    from apps.payments.models import Payment, Refund, RefundCase

    world, event, end = orders_world(case)
    amount = Decimal("10")
    for at in (end - EDGE, end, end + EDGE):
        order = EventOrder.objects.create(makerspace=world.space, event=event, buyer=world.actor, currency="usd",
                                          status="paid", total=amount, subtotal=amount, paid_at=at)
        line = EventOrderLine.objects.create(order=order, kind="ticket", quantity=1, unit_amount=amount, line_total=amount)
        seat = EventOrderSeat.objects.create(makerspace=world.space, event=event, order=order, line=line)
        payment = Payment.objects.create(makerspace=world.space, subject_type="event_order", subject_id=order.pk,
                                         member=world.actor, created_by=world.actor, amount=amount,
                                         currency="usd", status="paid_offline")
        freeze(patch, at)
        with transaction.atomic():
            assert invoke(seat, actor=world.actor, payment=payment) is None
        seat.refresh_from_db()
        assert (seat.status, seat.voided_at) == ("void", at)
        due = EventOrderDue.objects.get(order=order, seat=seat)
        refund_case = RefundCase.objects.get(payment=payment, pk=due.refund_case_id)
        assert (due.kind, due.amount, refund_case.reason_code, refund_case.due_amount) == (
            "unfulfilled", amount, "order_unfulfilled", amount)
        assert not Refund.objects.filter(payment=payment).exists()


def paid_admission(invoke, case, patch):
    from apps.audit.models import AuditLog
    from apps.makerspaces import membership_admission, membership_admission_payments
    from apps.payments.models import Payment

    world, end = mk_world(case), case.bounds[1]
    advance = Mock(side_effect=lambda actor, row, policy, check_expiry=True: row)  # the caller has judged expiry itself
    patch.setattr(membership_admission, "advance", advance)
    ensure = Mock(return_value=NS())
    patch.setattr(membership_admission_payments, "ensure_join_allowed", ensure)
    for index, (at, expired) in enumerate(((end - EDGE, False), (end, True), (end + EDGE, True))):
        row = subject_request(world, str(index))
        row.expires_at = end
        row.save(update_fields=["expires_at"])
        payment = Payment.objects.create(makerspace=world.space, subject_type="membership_request", subject_id=row.pk,
                                         member=row.user, created_by=world.actor, amount=Decimal("10"),
                                         currency="usd", status="paid_offline")
        # An old charge, so that its time to pay ends before the application's expiry.
        Payment.objects.filter(pk=payment.pk).update(created_at=end - timedelta(days=30))
        payment.refresh_from_db()
        advance.reset_mock()
        with transaction.atomic():
            assert invoke(row, payment, now=at).pk == row.pk
        row.refresh_from_db()
        assert (row.state, advance.call_count) == (("expired", 0) if expired else ("awaiting_payment", 1))
        audits = AuditLog.objects.filter(makerspace=world.space, target_id=str(row.pk), action="membership.payment_after_expiry")
        assert list(audits.values_list("meta", flat=True)) == ([{"payment_id": payment.pk}] if expired else [])
        payment.refresh_from_db()
        assert payment.status == "paid_offline"


CASES = {
    key(module, operation): callable_case(key(module, operation), exercise)
    for module, operation, exercise in (
        ("events.orders_settlement", "settle_locked", settle),
        ("events.orders_settlement", "_void_duplicate_seat", void_duplicate),
        ("makerspaces.membership_admission_payments", "_complete_paid_admission", paid_admission),
    )
}
DATABASE_CASES = set(CASES)
