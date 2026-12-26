"""backend-B14 F8: every currency write path asks for the same confirmation. PostgreSQL."""

import pytest

from apps.audit.models import AuditLog
from apps.payments.models import MakerspacePaymentSettings
from tests.return_helpers import authenticated_client, make_member, make_space

pytestmark = pytest.mark.django_db


def priced_space(slug):
    space = make_space(slug)
    space.membership_dues_amount = 500
    space.save(update_fields=["membership_dues_amount"])
    return space, make_member(f"{slug}-manager", space)


@pytest.mark.parametrize("path,method", [("pricing/currency", "put"), ("profile", "patch")])
def test_currency_change_needs_confirmation_and_is_audited(path, method):
    space, manager = priced_space(f"b14-currency-{method}")
    send = getattr(authenticated_client(manager), method)
    url = f"/api/v1/admin/makerspace/{space.pk}/{path}"

    refused = send(url, {"default_currency": "eur"}, format="json")

    assert refused.status_code == 409
    assert refused.data["code"] == "currency_change_confirmation_required"
    assert [row["kind"] for row in refused.data["affected"]] == ["membership_dues"]
    assert not MakerspacePaymentSettings.objects.filter(makerspace=space, default_currency="eur").exists()

    accepted = send(url, {"default_currency": "eur", "confirm_reprice": True}, format="json")

    assert accepted.status_code == 200
    assert MakerspacePaymentSettings.objects.get(makerspace=space).default_currency == "eur"
    assert AuditLog.objects.filter(action="payment.currency_change_confirmed", makerspace=space).count() == 1


def test_a_venue_fee_not_charged_yet_asks_for_confirmation():
    from datetime import timedelta

    from django.utils import timezone

    from apps.events.models import Event, EventVenueFee

    space = make_space("b14-venue-fee")
    manager = make_member("b14-venue-fee-manager", space)
    start = timezone.now() + timedelta(days=5)
    event = Event.objects.create(makerspace=space, title="Hire", starts_at=start, ends_at=start + timedelta(hours=2))
    EventVenueFee.objects.create(makerspace=space, event=event, payer=manager, mode="custom", amount=5000)

    refused = authenticated_client(manager).patch(
        f"/api/v1/admin/makerspace/{space.pk}/profile", {"default_currency": "eur"}, format="json")

    assert refused.status_code == 409
    assert [row["kind"] for row in refused.data["affected"]] == ["venue_fees"]
