from decimal import Decimal

import pytest

from apps.events.models import EventOrder, EventOrderLine, EventOrderSeat, EventRegistration
from apps.events.serializers_registration_admin import EventRegistrationAdminSerializer
from apps.events.services_registration_tools import annotate_registration_restore_history, restore_registration
from apps.operations.cancellation_restore import RestoreRefused
from apps.payments.models import Payment
from tests.events.test_lane_b_roster_restore_queries import cancelled_row, roster


@pytest.mark.django_db
@pytest.mark.parametrize("history", ["deposit", "order_seat"])
def test_restore_checks_deposit_and_order_seat_history(roster, history):
    space, manager, _, event, now = roster
    row = cancelled_row(event, now)
    rows = annotate_registration_restore_history(EventRegistration.objects.filter(event=event))
    stale = rows.get(pk=row.pk)
    assert not stale.restore_has_charge

    if history == "deposit":
        Payment.objects.create(
            makerspace=space, created_by=manager, subject_type=Payment.SubjectType.EVENT_DEPOSIT,
            subject_id=row.pk, amount=Decimal("1.00"), currency="usd", status=Payment.Status.CANCELED,
        )
    else:
        order = EventOrder.objects.create(makerspace=space, event=event, buyer=manager, currency="usd")
        line = EventOrderLine.objects.create(
            order=order, kind=EventOrderLine.Kind.TICKET, label="Ticket",
            quantity=1, unit_amount=Decimal("1.00"), line_total=Decimal("1.00"),
        )
        EventOrderSeat.objects.create(
            makerspace=space, event=event, order=order, line=line, registration=row,
            status=EventOrderSeat.Status.VOID,
        )

    serializer = EventRegistrationAdminSerializer()
    assert serializer.get_restore_until(row) is None
    assert serializer.get_restore_until(rows.get(pk=row.pk)) is None
    with pytest.raises(RestoreRefused) as failure:
        restore_registration(stale, actor=manager)
    assert failure.value.status_code == 409
    assert failure.value.detail["code"] == "historical_charge"
    row.refresh_from_db()
    assert row.status == EventRegistration.Status.CANCELLED
