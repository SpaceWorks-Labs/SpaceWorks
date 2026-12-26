"""B14 r2 F4 (decision 2268): a price quoted before a currency change is never charged as the same
number in the new currency; staff quote it again."""
from datetime import timedelta
from decimal import Decimal

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.events.models import Event, EventRegistration
from apps.payments.models import MakerspacePaymentSettings, Payment
from tests.money_modes.helpers import OFFLINE, set_mode
from tests.return_helpers import authenticated_client, make_member, make_space

pytestmark = pytest.mark.django_db


def test_a_waiting_quote_in_the_old_currency_is_not_charged_until_quoted_again():
    space = set_mode(make_space("quote-currency"), "events", OFFLINE)
    manager = make_member("quote-currency-manager", space)
    member = make_member("quote-currency-guest", space)
    MakerspacePaymentSettings.objects.update_or_create(makerspace=space, defaults={"default_currency": "usd"})
    start = timezone.now() + timedelta(days=5)
    event = Event.objects.create(
        makerspace=space, title="Class", status=Event.Status.PUBLISHED, starts_at=start,
        ends_at=start + timedelta(hours=2), payment_amount=Decimal("6"), registration_requires_approval=True)
    row = EventRegistration.objects.create(
        event=event, member=member, name="Guest", email="guest@example.test", phone="123",
        status=EventRegistration.Status.WAITLISTED, quoted_amount=Decimal("500"), quoted_currency="inr")
    client = authenticated_client(manager)

    promoted = client.post(reverse("admin-event-registration-promote", args=[row.pk]), {}, format="json")

    assert promoted.status_code == 200, promoted.data
    assert promoted.data["quote_outdated"] is True
    assert not Payment.objects.filter(subject_id=row.pk, subject_type="event_registration").exists()
    assert AuditLog.objects.filter(action="event.registration_quote_outdated", makerspace=space).count() == 1

    requoted = client.post(reverse("admin-event-registration-requote", args=[row.pk]), {"amount": "6.00"},
                           format="json")

    assert requoted.status_code == 200, requoted.data
    assert AuditLog.objects.filter(action="event.registration_requoted", makerspace=space).count() == 1
    charge = Payment.objects.get(subject_id=row.pk, subject_type="event_registration")
    assert (charge.amount, charge.currency) == (Decimal("6"), "usd")
    assert requoted.data["quote_outdated"] is False
    again = client.post(reverse("admin-event-registration-requote", args=[row.pk]), {"amount": "9.00"}, format="json")
    assert again.status_code == 409 or again.status_code == 400
