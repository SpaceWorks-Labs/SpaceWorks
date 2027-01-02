from datetime import date
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from django.db import IntegrityError
from django.urls import reverse
from django.utils import timezone
from reportlab.platypus import Paragraph
from rest_framework.test import APIClient

from apps.payments.donations import identity, notices, services, tasks, tax_receipt_pdf
from apps.payments.donations.models import Donation, DonationPledge, Sponsor, SponsorPerk, SponsorTier, SponsorshipCharge
from apps.payments.donations.pledges import raise_period
from apps.payments.donations.views_staff import payments_by_gift
from apps.payments.models import Payment
from tests.l18_local.helpers import CODE, client, fixed_code, give_url, setup


def test_tax_receipt_applies_staff_pii_visibility_to_name_address_and_pan(monkeypatch):
    rendered = []

    def paragraph(text, style, *, bold=False):
        rendered.append(text)
        return Paragraph(text, style)

    monkeypatch.setattr("apps.operations.printable_pdf.document_paragraph", paragraph)
    monkeypatch.setattr(tax_receipt_pdf, "_issuer", lambda space: ("Space", ""))
    monkeypatch.setattr(tax_receipt_pdf, "returned_amount", lambda donation: Decimal("0"))
    donation = SimpleNamespace(
        pk=1, makerspace=object(), tax_receipt={"number": "80G-1"}, currency="inr", amount=Decimal("20"),
        campaign_id=None, donor_name="Example Giver",
        tax_detail=SimpleNamespace(pan="ABCDE1234F", address="Example private address"),
    )

    response = tax_receipt_pdf.pdf_response(donation, show_pan=False)

    assert response.status_code == 200 and response.content.startswith(b"%PDF-")
    assert response["Cache-Control"] == "private, no-store"
    assert donation.donor_name not in rendered
    assert donation.tax_detail.address not in rendered
    assert donation.tax_detail.pan not in rendered
    assert "••••••234F" in rendered


@pytest.mark.django_db
def test_failed_pledge_charge_does_not_advance_the_period(monkeypatch):
    space, _, donor = setup("line-money-pledge", "finance.recurring_donations", "charges.enabled", "charges.donations")
    today = date(2026, 12, 18)
    pledge = DonationPledge.objects.create(
        makerspace=space, donor=donor, amount=Decimal("20"), currency="inr", interval="monthly",
        starts_on=today, next_due_on=today, created_by=donor,
    )

    def fail(*args, **kwargs):
        raise IntegrityError("ledger insert failed")

    with monkeypatch.context() as patch:
        patch.setattr(services, "create_gift", fail)
        with pytest.raises(IntegrityError, match="ledger insert failed"):
            raise_period(pledge, today)

    pledge.refresh_from_db()
    assert pledge.next_due_on == today
    assert not Donation.objects.filter(pledge=pledge).exists()
    assert raise_period(pledge, today).period_start == today


@pytest.mark.django_db
def test_sponsor_perk_refuses_two_owners_before_insert():
    space, manager, _ = setup("line-money-perk-owner", "finance.sponsors")
    sponsor = Sponsor.objects.create(makerspace=space, name="Sponsor")
    tier = SponsorTier.objects.create(makerspace=space, name="Tier")
    url = reverse("admin-sponsor-perks", args=[space.pk])

    response = client(manager).post(url, {"sponsor": sponsor.pk, "tier": tier.pk, "description": "Banner"},
                                    format="json")

    assert (response.status_code, response.json()["code"]) == (400, "perk_owner_invalid")
    assert not SponsorPerk.objects.filter(makerspace=space).exists()


@pytest.mark.django_db
def test_sponsor_partial_patch_checks_against_stored_start():
    space, manager, _ = setup("line-money-sponsor-window", "finance.sponsors")
    sponsor = Sponsor.objects.create(makerspace=space, name="Sponsor", starts_on=date(2026, 12, 18))
    url = reverse("admin-sponsor", args=[space.pk, sponsor.pk])

    response = client(manager).patch(url, {"ends_on": "2026-12-17"}, format="json")

    assert response.status_code == 400
    assert response.data["ends_on"][0].code == "invalid"
    sponsor.refresh_from_db()
    assert sponsor.ends_on is None


@pytest.mark.django_db
def test_guest_gift_bearer_responses_are_private(monkeypatch):
    space, _, _ = setup("line-money-guest-cache", "charges.enabled", "charges.donations")
    fixed_code(monkeypatch)
    api = APIClient()
    guest = {"donor_email": "line-money@example.test"}
    issue = api.post(reverse("public-donation-email-code", args=[space.slug]), guest, format="json")
    assert issue.status_code == 202
    created = api.post(give_url(space), {**guest, "donor_name": "Guest", "email_code": CODE, "amount": "20"},
                       format="json")
    assert created.status_code == 201
    assert created["Cache-Control"] == "private, no-store"

    token = created.json()["status_token"]
    status = api.get(reverse("public-donation-status", args=[token]))
    assert status.status_code == 200
    assert status["Cache-Control"] == "private, no-store"

    refused = api.post(reverse("public-donation-checkout", args=[token]))
    assert (refused.status_code, refused.json()["code"]) == (503, "payments_unavailable")
    assert refused["Cache-Control"] == "private, no-store"


def test_staff_gift_payments_use_the_requested_makerspace(monkeypatch):
    rows = Mock(return_value=[])
    monkeypatch.setattr(Payment.objects, "filter", rows)

    assert payments_by_gift([SimpleNamespace(pk=42)], 7) == {}
    rows.assert_called_once_with(makerspace_id=7, subject_type=Payment.SubjectType.DONATION, subject_id__in=[42])


def test_retired_person_cannot_supply_an_authenticated_donor_identity():
    user = SimpleNamespace(is_authenticated=True, is_active=True, account_kind="member", retired_at=timezone.now())
    assert identity._person(user) is None


@pytest.mark.django_db
def test_sponsor_return_without_a_payment_is_not_found():
    space, manager, _ = setup("line-money-sponsor-return", "finance.sponsors")
    sponsor = Sponsor.objects.create(makerspace=space, name="Sponsor")
    charge = SponsorshipCharge.objects.create(
        makerspace=space, sponsor=sponsor, amount=Decimal("20"), currency="inr", created_by=manager,
    )

    response = client(manager).post(reverse("admin-sponsor-charge-return", args=[space.pk, charge.pk]),
                                    {"reason": "Duplicate"}, format="json")
    assert (response.status_code, response.json()["code"]) == (404, "not_found")


@pytest.mark.django_db
@pytest.mark.parametrize("closed_by", ["fulfilled", "archive"])
def test_sponsor_perk_is_rechecked_after_discovery_and_before_delivery(monkeypatch, closed_by):
    space, _, _ = setup("line-money-perk-reminder", "finance.sponsors")
    sponsor = Sponsor.objects.create(makerspace=space, name="Sponsor")
    today = timezone.localdate()
    perk = SponsorPerk.objects.create(makerspace=space, sponsor=sponsor, description="Banner", due_on=today)
    send = Mock()
    monkeypatch.setattr(notices, "notify_perk_due", send)
    envelope = SimpleNamespace(event="perk_due", audience="staff", context={"row_id": perk.pk},
                               makerspace_id=space.pk)
    assert notices.eligible(envelope)
    if closed_by == "fulfilled":
        SponsorPerk.objects.filter(pk=perk.pk).update(fulfilled_at=timezone.now())
    else:
        Sponsor.objects.filter(pk=sponsor.pk).update(archived_at=timezone.now())

    assert not tasks.remind_perk(perk.pk, today)
    assert not notices.eligible(envelope)
    perk.refresh_from_db()
    assert perk.reminded_on is None
    send.assert_not_called()
