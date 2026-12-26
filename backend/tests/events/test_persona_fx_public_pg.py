"""persona-fx-public (PostgreSQL): account-only tickets cancel, accessibility notes reach the public bootstrap."""

from datetime import timedelta

import pytest
from django.urls import reverse
from rest_framework.test import APIClient

from apps.audit.models import AuditLog
from apps.events.models import EventRegistration
from apps.events.notices_r2_l2 import payment_due
from tests.events.collab_helpers import client_for
from tests.events.ticketing_helpers import account, event_space, open_event, signup
from tests.return_helpers import authenticated_client, make_member

pytestmark = pytest.mark.django_db


def test_account_only_ticket_says_whether_the_guest_may_cancel():
    space = event_space("fx-public-ticket")
    event = open_event(space)
    guest = account("fx-public-guest")
    assert signup(event, guest).status_code == 201
    registration = EventRegistration.objects.get(event=event, member=guest)
    ticket = client_for(guest).get(reverse("member-event-ticket", args=[space.pk, registration.pk]))
    assert ticket.status_code == 200, ticket.data
    assert ticket.data["can_cancel"] is True and ticket.data["cancellation_cutoff_at"]
    event.cancellation_cutoff_hours = 48
    event.save(update_fields=["cancellation_cutoff_hours"])
    assert client_for(guest).get(reverse("member-event-ticket", args=[space.pk, registration.pk])).data["can_cancel"] is False


def test_payment_due_follows_the_price_not_the_payment_row():
    space = event_space("fx-public-paid")
    event = open_event(space, payment_amount="12.00")
    guest = account("fx-public-payer")
    assert signup(event, guest).status_code == 201
    registration = EventRegistration.objects.select_related("event__makerspace").get(event=event, member=guest)
    assert registration.status == "registered" and payment_due(registration) is True
    free = open_event(space)
    free.starts_at, free.ends_at = free.starts_at + timedelta(days=1), free.ends_at + timedelta(days=1)
    free.save(update_fields=["starts_at", "ends_at"])
    assert signup(free, guest).status_code == 201
    assert payment_due(EventRegistration.objects.get(event=free, member=guest)) is False


def test_accessibility_notes_are_edited_audited_and_public_only_when_set():
    space = event_space("fx-public-a11y")
    manager = make_member("fx-public-manager", space)
    client = authenticated_client(manager)
    bootstrap = f"/api/v1/bootstrap?slug={space.slug}"
    assert "accessibility_notes" not in client.get(bootstrap).data["makerspace"]
    saved = client.patch(f"/api/v1/admin/makerspaces/{space.pk}", {"accessibility_notes": "Step-free entrance at the side door."}, format="json")
    assert saved.status_code == 200, saved.data
    assert saved.data["accessibility_notes"] == "Step-free entrance at the side door."
    assert client.get(bootstrap).data["makerspace"]["accessibility_notes"] == "Step-free entrance at the side door."
    assert APIClient().get(bootstrap).data["makerspace"]["accessibility_notes"] == "Step-free entrance at the side door."
    entry = AuditLog.objects.filter(makerspace=space, action="makerspace.updated").latest("pk")
    assert "accessibility_notes" in str(entry.meta)
    too_long = client.patch(f"/api/v1/admin/makerspaces/{space.pk}", {"accessibility_notes": "x" * 1001}, format="json")
    assert too_long.status_code == 400


def test_pay_link_names_the_space_and_gives_a_reference_only_once_settled():
    """persona-fx-public F10: a way back to the space, and a receipt reference after payment, never before."""
    from apps.payments.models import Payment
    from apps.payments.pay_links import create_link
    from apps.payments.reconciliation import mark_offline
    from tests.l5_local.helpers import accountless, setup
    from tests.return_helpers import settlement_details

    space, manager, _ = setup("fx-public-paylink", "billing.pay_links")
    payment = accountless(space, manager)
    _link, token = create_link(actor=manager, makerspace_id=space.pk, payment_id=payment.pk)
    pending = APIClient().get(f"/api/v1/public/pay/{token}")
    assert pending.status_code == 200, pending.data
    assert pending.data["makerspace_slug"] == space.slug and pending.data["reference"] is None
    mark_offline(Payment.objects.get(pk=payment.pk), manager, settlement_details())
    settled = APIClient().get(f"/api/v1/public/pay/{token}")
    assert settled.status_code == 200, settled.data
    assert settled.data["reference"] == f"#{payment.pk}"


def test_settled_pay_link_returns_no_payment_instructions():
    """persona-fx-public r2 F4: instructions are for paying; once the charge is settled they are not returned."""
    from apps.payments.models import MakerspaceBillingSettings, Payment
    from apps.payments.pay_links import create_link
    from apps.payments.reconciliation import mark_offline
    from tests.l5_local.helpers import accountless, setup
    from tests.return_helpers import settlement_details

    space, manager, _ = setup("fx-public-paylink-instr", "billing.pay_links")
    MakerspaceBillingSettings.objects.update_or_create(makerspace=space, defaults={"payment_instructions": "Bank transfer to IBAN X"})
    payment = accountless(space, manager)
    _link, token = create_link(actor=manager, makerspace_id=space.pk, payment_id=payment.pk)
    assert APIClient().get(f"/api/v1/public/pay/{token}").data["instructions"] == "Bank transfer to IBAN X"
    mark_offline(Payment.objects.get(pk=payment.pk), manager, settlement_details())
    settled = APIClient().get(f"/api/v1/public/pay/{token}")
    assert settled.status_code == 200, settled.data
    assert settled.data["instructions"] == "" and settled.data["upi"] is None


def test_pay_link_read_names_the_checkout_attempt_of_its_charge():
    """persona-fx-public r3 F1: the return page matches this value against the one in the return address."""
    from apps.payments.pay_links import checkout_attempt, completion_url, create_link
    from tests.l5_local.helpers import accountless, setup

    space, manager, _ = setup("fx-public-attempt", "billing.pay_links")
    payment = accountless(space, manager)
    _link, token = create_link(actor=manager, makerspace_id=space.pk, payment_id=payment.pk)
    read = APIClient().get(f"/api/v1/public/pay/{token}")
    assert read.status_code == 200, read.data
    assert read.data["attempt"] == checkout_attempt(payment.pk)
    assert completion_url(payment.pk).endswith(f"/pay/complete?attempt={read.data['attempt']}")
    assert str(payment.pk) != read.data["attempt"]
