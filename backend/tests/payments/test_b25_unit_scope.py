"""backend-B25 F2: a unit-limited staff member cannot write on another unit's charge."""
from decimal import Decimal

import pytest
from django.utils import timezone

from apps.makerspaces.models import MakerspaceMembership, MembershipUnit, MemberUnit, StaffUnitScope
from apps.payments.documents import issue_receipt
from apps.payments.models import Payment, PaymentCaptureFlag, PaymentPayLink, Refund
from apps.payments.views_documents import scoped_documents
from tests.l5_local.helpers import accountless, client, dues, setup, switch

pytestmark = pytest.mark.django_db


def _world(slug):
    """A space whose `lead` (record_payment) is limited to unit North; the payer is in no unit."""
    space, lead, payer = setup(slug, "billing.pay_links", "membership.units", "membership.unit_scoped_staff")
    north = MemberUnit.objects.create(makerspace=space, name="North", slug="north", code="N", path="/N/")
    south = MemberUnit.objects.create(makerspace=space, name="South", slug="south", code="S", path="/S/")
    StaffUnitScope.objects.create(makerspace=space, unit=north,
                                  membership=MakerspaceMembership.staff_tracks.get(makerspace=space, user=lead))
    MembershipUnit.objects.create(makerspace=space, unit=south,
                                  membership=MakerspaceMembership.objects.get(makerspace=space, user=payer))
    return space, lead, payer


def _post(user, space, payment_id, suffix, body=None):
    return client(user).post(f"/api/v1/admin/makerspace/{space.pk}/payments/{payment_id}/{suffix}", body or {},
                             format="json")


def _receipt():
    return {"method": "cash", "reference": "R1", "refunded_at": timezone.now().isoformat()}


@pytest.mark.parametrize("suffix,status,body", [
    ("refund", Payment.Status.PAID_ONLINE, {"amount": "10.00"}),
    ("refund-offline", Payment.Status.PAID_OFFLINE, {"amount": "10.00", "reason": "x", "receipt": None}),
])
def test_refunds_answer_an_out_of_unit_charge_like_a_missing_one(suffix, status, body):
    space, lead, payer = _world(f"b25-{suffix}")
    payment = dues(space, payer)
    Payment.objects.filter(pk=payment.pk).update(status=status, provider=Payment.Provider.STRIPE)
    if "receipt" in body:
        body = {**body, "receipt": _receipt()}

    outside = _post(lead, space, payment.pk, suffix, body)
    missing = _post(lead, space, payment.pk + 999999, suffix, body)

    assert (outside.status_code, outside.json()) == (404, missing.json())
    assert not Refund.objects.filter(payment=payment).exists()


def test_a_pay_link_for_a_guest_charge_is_not_the_unit_leads_to_make():
    space, lead, _payer = _world("b25-link")
    payment = accountless(space, lead)

    response = _post(lead, space, payment.pk, "pay-link")

    assert response.status_code == 404
    assert not PaymentPayLink.objects.filter(payment=payment).exists()
    assert payment.amount == Decimal("75.00")


def test_a_lead_still_refunds_a_member_inside_their_unit():
    space, lead, payer = _world("b25-inside")
    MembershipUnit.objects.filter(makerspace=space).update(
        unit=MemberUnit.objects.get(makerspace=space, code="N"))
    payment = dues(space, payer)
    Payment.objects.filter(pk=payment.pk).update(status=Payment.Status.PAID_OFFLINE)

    response = _post(lead, space, payment.pk, "refund-offline",
                     {"amount": "10.00", "reason": "x", "receipt": _receipt()})

    assert response.status_code == 200, response.json()
    assert Refund.objects.get(payment=payment).amount == Decimal("10.00")


def _flag(space, payment):
    return PaymentCaptureFlag.objects.create(
        payment=payment, makerspace=space, kind=PaymentCaptureFlag.Kind.LATE, provider=Payment.Provider.STRIPE,
        provider_payment_id=f"pi_{payment.pk}", captured_minor=10000, captured_currency="inr",
        captured_amount=Decimal("100"), prior_status=Payment.Status.CANCELED)


@pytest.mark.parametrize(("unit", "status"), [("S", 404), ("N", 200)])
def test_a_flag_is_decided_only_inside_the_unit(unit, status):
    space, lead, payer = _world(f"b25-flag-{unit.lower()}")
    switch(space, "billing.capture_flags")
    MembershipUnit.objects.filter(makerspace=space).update(unit=MemberUnit.objects.get(makerspace=space, code=unit))
    flag = _flag(space, dues(space, payer))

    response = client(lead).post(f"/api/v1/admin/makerspace/{space.pk}/capture-flags/{flag.pk}/resolve",
                                 {"resolution": "acknowledged", "note": "refunded at the desk"}, format="json")

    assert response.status_code == status, response.json()
    flag.refresh_from_db()
    assert flag.is_open == (status == 404)


@pytest.mark.parametrize(("unit", "seen"), [("S", False), ("N", True)])
def test_receipts_are_listed_only_inside_the_unit(unit, seen):
    space, lead, payer = _world(f"b25-docs-{unit.lower()}")
    MembershipUnit.objects.filter(makerspace=space).update(unit=MemberUnit.objects.get(makerspace=space, code=unit))
    payment = dues(space, payer)
    Payment.objects.filter(pk=payment.pk).update(status=Payment.Status.PAID_OFFLINE)
    document = issue_receipt(payment)

    assert scoped_documents(lead, space.pk, "staff").filter(pk=document.pk).exists() == seen
