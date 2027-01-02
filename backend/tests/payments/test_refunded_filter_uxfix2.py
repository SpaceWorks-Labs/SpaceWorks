"""UX-PRO-FIX-2 (DEEP-UX-3 A11): the staff ledger lists charges with money sent back.

`refunded=true` narrows the scoped ledger to charges whose succeeded, un-amended refunds sum above zero;
a pending or failed refund does not count, and a bad value is refused, never ignored.
"""
import pytest
from django.urls import reverse

from apps.payments.models import Payment, Refund
from tests.fixed_roles.helpers import staff_account
from tests.payments.recon_f_helpers import pending_charge
from tests.return_helpers import authenticated_client

pytestmark = pytest.mark.django_db


def _charge(space, staff, member, label, subject_id):
    return Payment.objects.bulk_create([Payment(
        makerspace=space, member=member, created_by=staff, subject_type=Payment.SubjectType.LOAN_DEPOSIT,
        subject_id=subject_id, subject_label=label, amount="10.00", currency="usd", provider="stripe",
        status=Payment.Status.PAID_ONLINE)])[0]


def _refund(charge, staff, amount, status):
    Refund.objects.create(payment=charge, amount=amount, currency="usd", status=status, provider="stripe",
                          created_by=staff)


def test_refunded_true_lists_only_charges_with_a_succeeded_refund():
    space, staff, unpaid = pending_charge("uxfix2-ref")
    full = _charge(space, staff, unpaid.member, "Full refund", 991)
    part = _charge(space, staff, unpaid.member, "Part refund", 992)
    waiting = _charge(space, staff, unpaid.member, "Refund pending", 993)
    _refund(full, staff, "10.00", "succeeded")
    _refund(part, staff, "4.00", "succeeded")
    _refund(waiting, staff, "10.00", "pending")
    client = authenticated_client(staff_account(space, "uxfix2-ref-sm", "space_manager"))
    url = reverse("payment-reconciliation-list", args=[space.pk])

    response = client.get(url, {"refunded": "true"})
    assert response.status_code == 200, response.content
    assert {row["id"] for row in response.json()["results"]} == {full.pk, part.pk}
    everything = {row["id"] for row in client.get(url).json()["results"]}
    assert {unpaid.pk, waiting.pk} <= everything
    bad = client.get(url, {"refunded": "yes"})
    assert bad.status_code == 400 and b"refunded" in bad.content
