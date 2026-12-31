"""A ticket claim mail that waited is asked again right before it is sent (decision 2404)."""
from datetime import timedelta

import pytest
from django.utils import timezone

from apps.events.models import Event
from apps.events.orders_attendees import prepare_invite
from apps.integrations.models import EmailLog
from apps.payments.services_refunds_offline import record_offline_refund
from tests.events.orders_helpers import settle_offline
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
