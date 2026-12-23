"""backend-B25 F2: a unit-limited staff member cannot write on another unit's charge."""
from decimal import Decimal

import pytest
from django.utils import timezone

from apps.makerspaces.models import MakerspaceMembership, MembershipUnit, MemberUnit, StaffUnitScope
from apps.payments.models import Payment, PaymentPayLink, Refund
from tests.l5_local.helpers import accountless, client, dues, setup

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
