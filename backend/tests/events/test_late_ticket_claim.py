"""A ticket claim mail that waited is asked again right before it is sent (decision 2404)."""
from datetime import timedelta
from uuid import uuid4

import pytest
from django.utils import timezone

from apps.audit.services import record
from apps.events.models import Event
from apps.events.orders_attendees import prepare_invite
from apps.events.orders_checkout import place_order
from apps.integrations.models import EmailLog
from apps.payments.services_refunds_offline import record_offline_refund
from tests.events.orders_helpers import l6_space, settle_offline, ticketed_event, verified
from tests.events.test_settlement_invitation_delivery_r25_cx11a import name_somebody_else, named_order

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_events, pytest.mark.usefixtures("events_rail")]


@pytest.mark.parametrize("kind", ["tickets", "pass"])
@pytest.mark.parametrize("change", ["refunded", "cancelled", "ended"])
def test_a_claim_mail_is_dropped_once_it_is_no_longer_true(kind, change):
    world = named_order(kind)
    seat = name_somebody_else(world, "late-attendee@example.org")
    settle_offline(world.payment, world.staff)
    log = EmailLog.objects.get(makerspace=world.space, event="ticket_claim_invite")
    assert prepare_invite(log) is True
    if change == "refunded":
        world.payment.refresh_from_db()
        record_offline_refund(world.payment, amount=world.payment.amount, reason="", actor=world.staff,
                              receipt={"method": "cash", "reference": "", "refunded_at": timezone.now()})
    elif change == "cancelled":
        Event.objects.filter(pk=seat.event_id).update(status=Event.Status.CANCELLED)
    else:
        past = timezone.now() - timedelta(days=1)
        Event.objects.filter(pk=seat.event_id).update(starts_at=past, ends_at=past, registration_cutoff_at=None)
    assert prepare_invite(log) is False


def test_money_back_for_one_place_leaves_the_other_places_mail():
    suffix = uuid4().hex[:10]
    space = l6_space("late-claim-" + suffix)
    space.enabled_modules = sorted(set(space.enabled_modules) | {"email"})
    space.save(update_fields=["enabled_modules"])
    buyer = verified("late-buyer-" + suffix)
    _, target, staff, ticket = ticketed_event(space, amount=30)
    order, payment = place_order(target, member=buyer, actor=buyer,
                                 request={"tickets": [{"ticket_type_id": ticket.pk, "quantity": 2}]})
    first, second = order.seats.order_by("pk")
    for seat, address in ((first, "one@example.org"), (second, "two@example.org")):
        order.seats.filter(pk=seat.pk).update(attendee_email=address, buyer_seat=False)
    record(buyer, "event.order_attendees_updated", makerspace=space, target=order,
           meta={"order_id": order.pk, "seats": [first.pk, second.pk]})
    settle_offline(payment, staff)
    logs = {str(log.source_id): log for log in EmailLog.objects.filter(makerspace=space, event="ticket_claim_invite")}
    payment.refresh_from_db()
    record_offline_refund(payment, amount=payment.amount / 2, reason="", actor=staff, seat_ids=[first.pk],
                          receipt={"method": "cash", "reference": "", "refunded_at": timezone.now()})
    assert prepare_invite(logs[str(first.pk)]) is False
    assert prepare_invite(logs[str(second.pk)]) is True
