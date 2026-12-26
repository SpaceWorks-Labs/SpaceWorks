"""Gifts, sponsor charges and ticket offers sent twice with one Idempotency-Key."""
from uuid import uuid4

import pytest
from django.urls import reverse

from apps.audit.command_retry import REPEAT_HEADER
from apps.events.models import EventTicketTransfer
from apps.payments.donations.models import Donation, Sponsor
from apps.payments.models import Payment
from tests.events.collab_helpers import client_for
from tests.events.orders_helpers import place, settings_for, ticketed_event, verified
from tests.l18_local.helpers import client, give_url, setup

pytestmark = [pytest.mark.django_db, pytest.mark.area_api_contract, pytest.mark.area_audit]
CASES = (
    "apps.events.views_ticketing_claims.TicketTransferOfferView:POST",
    "apps.payments.donations.views_public.DonationCreateView:POST",
    "apps.payments.donations.views_sponsors.ChargeListView:POST",
)


def triple(api, url, body, changed, key="d02-once"):
    return tuple(api.post(url, payload, format="json", HTTP_IDEMPOTENCY_KEY=key)
                 for payload in (body, body, changed))


def test_public_gift_replays_one_donation_and_refuses_another_amount():
    space, _manager, donor = setup("d02-give", "charges.enabled", "charges.donations")
    first, again, other = triple(client(donor), give_url(space), {"amount": "75"}, {"amount": "90"})
    assert (first.status_code, again.status_code // 100) == (201, 2), (first.content, again.content)
    assert (other.status_code, other.json()["code"]) == (409, "idempotency_key_reused")
    assert Donation.objects.filter(makerspace=space).count() == 1
    assert Payment.objects.filter(makerspace=space).count() == 1


def test_sponsor_charge_replays_one_debt_and_refuses_another_amount():
    space, manager, _donor = setup("d02-sponsor", "finance.sponsors", "charges.enabled", "charges.donations")
    space.enabled_modules = sorted({*space.enabled_modules, "payments"})
    space.save(update_fields=["enabled_modules"])
    sponsor = Sponsor.objects.create(makerspace=space, name="Maker Mart")
    url = reverse("admin-sponsor-charges", args=[space.pk, sponsor.pk])
    first, again, other = triple(client(manager), url, {"amount": "100.00"}, {"amount": "120.00"})
    assert (first.status_code, again.status_code) == (201, 201) and first.data == again.data, first.data
    assert again.headers[REPEAT_HEADER]
    assert (other.status_code, other.data["code"]) == (409, "idempotency_conflict")
    assert sponsor.charges.count() == 1


def test_ticket_offer_replays_one_transfer_and_refuses_another_address(django_capture_on_commit_callbacks):
    space, event, _staff, ticket = ticketed_event(amount=0)
    settings_for(event, transfers_allowed=True)
    owner = verified("d02-transfer-owner")
    with django_capture_on_commit_callbacks(execute=True):
        place(owner, event, [{"ticket_type_id": ticket.pk, "quantity": 1}])
    url = reverse("member-ticket-transfer",
                  kwargs={"makerspace_id": space.pk, "pk": owner.event_registrations.get().pk})
    with django_capture_on_commit_callbacks(execute=True):
        first, again, other = triple(client_for(owner), url, {"email": "friend@example.test"},
                                     {"email": "someone@example.test"}, key=str(uuid4()))
    assert (first.status_code, again.status_code) == (201, 200), (first.data, again.data)
    assert (other.status_code, other.data["code"]) == (409, "idempotency_key_reused")
    assert EventTicketTransfer.objects.count() == 1
