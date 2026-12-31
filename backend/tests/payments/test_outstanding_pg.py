"""Decision 2412 on PostgreSQL: every total and staff queue of money owed gives the same answer."""
from datetime import timedelta
from decimal import Decimal

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from apps.accounts import rbac
from apps.makerspaces.models import MakerspaceMembership, MembershipRequest
from apps.operations.dashboard_counts import build_dashboard
from apps.operations.reports_finance import build_payments_ledger
from apps.operations.reports_payments import build_payment_reconciliation
from apps.operations.reports_payments_ageing import build_payments_ageing
from apps.payments import area_queue, outstanding
from apps.payments.models import Payment, PaymentClaim
from apps.payments.reconciliation import list_payments
from tests.l5_local.helpers import accountless, dues, setup

pytestmark = pytest.mark.django_db

PENDING = Payment.Status.PENDING


def _space():
    """One real debt (a loan deposit, 75) and one charge of somebody who left (100)."""
    space, manager, payer = setup("outstanding")
    real = accountless(space, manager)
    dead = dues(space, payer)
    MakerspaceMembership.objects.filter(pk=dead.subject_id).update(status="revoked", revoked_at=timezone.now())
    return space, manager, payer, real, dead


def _totals(space, manager):
    ledger = build_payments_ledger(space.pk, actor=manager).records
    reconciliation = build_payment_reconciliation(space.pk, actor=manager).records
    ageing = build_payments_ageing(space.pk, actor=manager, now=timezone.now() + timedelta(seconds=1)).records
    queue = area_queue.summary(manager, space)
    return {
        "ledger": sum(row["owed_amount"] for row in ledger),
        "reconciliation": sum(row["outstanding_amount"] for row in reconciliation),
        "ageing": sum(row["outstanding_amount"] for row in ageing),
        "queue": sum(Decimal(amount) for group in queue for amount in group["owed"].values()),
    }


def test_every_total_and_list_leaves_out_the_same_charge_and_changes_nothing():
    space, manager, _payer, real, dead = _space()
    assert set(_totals(space, manager).values()) == {Decimal("75.00")}
    listed = list_payments(actor=manager, makerspace_id=space.pk, status=PENDING)
    assert [row.pk for row in listed] == [real.pk]
    everything = list_payments(actor=manager, makerspace_id=space.pk)
    assert {row.pk for row in everything} == {real.pk, dead.pk}
    counts = build_dashboard(space, actor=manager)
    assert counts["pending_payments"] == 1 and counts["outstanding_by_currency"] == {"inr": "75.00"}
    dead.refresh_from_db()
    assert dead.status == PENDING


def test_a_payment_staff_still_check_is_still_owed():
    space, manager, payer, _real, dead = _space()
    PaymentClaim.objects.create(payment=dead, makerspace=space, claimant=payer, reference="UTR1234567",
                                amount=dead.amount, currency="inr", paid_on=timezone.localdate())
    assert set(_totals(space, manager).values()) == {Decimal("175.00")}


def test_the_query_count_does_not_grow_with_the_number_of_charges():
    space, manager, payer, *_ = _space()
    rows = rbac.scope_by_action(manager, rbac.Action.VIEW_FINANCE, Payment.objects.filter(makerspace=space))
    with CaptureQueriesContext(connection) as few:
        outstanding.uncollectable_ids(rows)
    for _ in range(5):
        extra = dues(space, payer)
        MakerspaceMembership.objects.filter(pk=extra.subject_id).update(status="revoked")
    with CaptureQueriesContext(connection) as many:
        assert len(outstanding.uncollectable_ids(rows)) == 6
    assert len(many) == len(few)


def test_a_closed_applications_stuck_charge_is_in_no_total_unless_a_claim_is_open():
    space, manager, payer, _real, _dead = _space()
    application = MembershipRequest.objects.create(
        makerspace=space, user=payer, requested_by=payer, kind="request", state="expired", admission_managed=True)
    stuck = Payment.objects.create(
        makerspace=space, member=payer, created_by=payer, amount=Decimal("30.00"), currency="inr",
        subject_type=Payment.SubjectType.MEMBERSHIP_REQUEST, subject_id=application.pk)
    assert set(_totals(space, manager).values()) == {Decimal("75.00")}
    PaymentClaim.objects.create(payment=stuck, makerspace=space, claimant=payer, reference="UTR7654321",
                                amount=stuck.amount, currency="inr", paid_on=timezone.localdate())
    assert set(_totals(space, manager).values()) == {Decimal("105.00")}
