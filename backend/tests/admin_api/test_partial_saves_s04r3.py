"""screens-04-r3 F2: a form that was open for long sends only what the person changed, and the rest keeps its stored value."""
from decimal import Decimal

import pytest
from django.urls import reverse

from apps.admin_api.serializers_email_templates import with_stored_text
from apps.card_designs.serializers_staff_cards import StaffCardNumberingSerializer
from apps.events.serializers_ticketing_staff import EventRefundPolicyInputSerializer, SalesSettingsSerializer


@pytest.mark.parametrize("serializer, body", (
    (StaffCardNumberingSerializer, {"prefix": "TEAM"}), (EventRefundPolicyInputSerializer, {"partial_percent": 40}),
    (SalesSettingsSerializer, {"max_tickets_per_order": 4}),
))
def test_a_field_that_was_not_sent_is_not_made_up(serializer, body):
    data = serializer(data=body, partial=True)
    data.is_valid(raise_exception=True)
    assert dict(data.validated_data) == body


def test_an_email_text_keeps_the_parts_that_were_not_sent():
    current = {"subject": "Old", "text_body": "Text", "html_body": "<p>Text</p>", "is_active": True, "label": "x"}
    assert with_stored_text({"subject": "New"}, current) == {
        "subject": "New", "text_body": "Text", "html_body": "<p>Text</p>", "is_active": True}
    assert with_stored_text(["not", "an", "object"], current) == ["not", "an", "object"]


@pytest.mark.django_db
def test_refund_terms_and_venue_fee_keep_a_colleagues_change():
    from apps.events.models import EventSalesSettings, EventVenueFee
    from tests.events.collab_helpers import client_for
    from tests.events.orders_helpers import ticketed_event, verified
    from tests.events.test_refund_override import POLICY

    _space, event, staff, _ticket = ticketed_event(amount=20)
    client, organiser = client_for(staff), verified("organiser")
    refund = reverse("admin-event-refund-policy", kwargs={"pk": event.pk})
    assert client.post(refund, POLICY, format="json").status_code == 200
    assert client.post(refund, {"partial_percent": 60}, format="json").status_code == 200
    row = EventSalesSettings.objects.get(event=event)
    assert (row.refund_override, row.full_before_minutes, row.partial_percent, row.policy_text) == (True, 1440, 60, POLICY["policy_text"])

    event.created_by = organiser  # the payer needs standing in the space or the event (venue_fees.payer_has_standing)
    event.save(update_fields=["created_by"])
    venue = reverse("admin-event-venue-fee", kwargs={"pk": event.pk})
    assert client.put(venue, {"amount": "5.00"}, format="json").status_code == 400  # the first save names payer and mode
    first = client.put(venue, {"payer_id": organiser.pk, "mode": "custom", "basis": "per_hour", "amount": "50.00"}, format="json")
    assert first.status_code == 200, first.data
    assert client.put(venue, {"amount": "75.00"}, format="json").status_code == 200
    fee = EventVenueFee.objects.get(event=event)
    assert (fee.payer_id, fee.mode, fee.basis, fee.amount) == (organiser.pk, "custom", "per_hour", Decimal("75"))
