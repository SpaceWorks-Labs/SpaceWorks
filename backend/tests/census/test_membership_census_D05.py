"""Admission sums and membership pro-rata refunds execute real services and policies."""
from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest

from apps.audit.models import AuditLog
from apps.makerspaces.membership_admission_payments import charge_admission
from apps.makerspaces.models import MakerspaceMembershipSettings, MembershipPlan, MembershipRequest, MembershipTerm
from apps.payments.models import Payment, Refund, RefundPolicy
from apps.payments.refund_policy import assess
from apps.payments.services import create_payment
from tests.census.test_ledger_census_D05 import money_world as money_world

pytestmark = [pytest.mark.django_db, pytest.mark.area_payments_ledger]


def admission(world, currency, amount, fee, name="Census plan"):
    payer = world.subjects["membership"][2]
    plan = MembershipPlan.objects.create(makerspace=world.space, name=name, interval="monthly",
        amount=Decimal(amount), currency=currency, joining_fee=None)
    row = MembershipRequest.objects.create(makerspace=world.space, user=payer, kind="request",
        state="awaiting_payment", selected_plan=plan)
    policy = MakerspaceMembershipSettings(makerspace=world.space, joining_fee=Decimal(fee), joining_fee_currency=currency)
    return row, policy


@pytest.mark.parametrize("currency", ("usd", "kwd", "jpy"))
@pytest.mark.parametrize("amount,fee,expected", [("0", "0", "0"), ("10", "2", "12")])
def test_admission_zero_or_one_complete_charge_with_one_audit(money_world, currency, amount, fee, expected):
    w = money_world
    row, policy = admission(w, currency, amount, fee)
    before = AuditLog.objects.count()
    payment = charge_admission(row, w.actor, policy)
    row.refresh_from_db()
    assert (row.first_term_amount, row.joining_fee, row.charge_currency) == (Decimal(amount), Decimal(fee), currency)
    if Decimal(expected):
        assert (payment.amount, payment.currency, payment.provider, row.admission_payment_id) == (
            Decimal(expected), currency, "unclaimed", payment.pk)
        # charge_admission uses create_payment, including its audited bill.
        expected_actions = ["payment.created", "payment.document_issued"]
        assert Payment.objects.filter(makerspace=w.space).count() == 1
    else:
        assert payment is None
        assert Payment.objects.filter(makerspace=w.space).count() == 0
        expected_actions = []
    assert list(AuditLog.objects.order_by("pk").values_list("action", flat=True)[before:]) == expected_actions


@pytest.mark.parametrize("currency,raw,expected", [("usd", "1.235", "2.48"),
    ("kwd", "1.235", "2.48"), ("jpy", "9.500", "20")])
def test_admission_rounded_components_equal_the_charge(money_world, currency, raw, expected):
    row, policy = admission(money_world, currency, raw, raw)
    payment = charge_admission(row, money_world.actor, policy)
    assert (payment.amount, payment.currency) == (Decimal(expected), currency)


@pytest.mark.parametrize("currency,partial", [("usd", "3.33"), ("kwd", "3.33"), ("jpy", "3")])
@pytest.mark.parametrize("phase", ("full", "pro_rata", "none"))
def test_membership_policy_zero_full_and_pro_rata_keep_currency(money_world, currency, partial, phase):
    w = money_world
    membership = w.subjects["membership"][1]
    plan = MembershipPlan.objects.create(makerspace=w.space, name="Refund plan", interval="monthly", amount=10, currency=currency)
    starts = datetime(2026, 6, 1, tzinfo=timezone.utc)
    term = MembershipTerm.objects.create(membership=membership, plan=plan, starts_at=starts,
        ends_at=starts + timedelta(days=30), price=10, currency=currency)
    payment = create_payment(makerspace=w.space, subject_type="membership_term_start", subject_id=term.pk,
        member=membership.user, amount=Decimal(10), currency=currency, created_by=w.actor)
    from apps.payments.reconciliation import mark_offline
    from django.utils import timezone as django_timezone
    payment = mark_offline(payment, w.actor, {"method": "cash", "reference": "D05 term",
                                            "received_at": django_timezone.now()})
    RefundPolicy.objects.create(makerspace=w.space, area="membership", partial_mode="pro_rata", full_within_days=0)
    cancelled = {"full": starts - timedelta(days=1), "pro_rata": starts + timedelta(days=20),
                 "none": starts + timedelta(days=30)}[phase]
    before = AuditLog.objects.count()
    due, facts = assess(payment, reason_code="membership_cancelled", cancelled_at=cancelled)
    expected = {"full": "10", "pro_rata": partial, "none": "0"}[phase]
    assert (due, facts["currency"], facts["band"]) == (Decimal(expected), currency, phase)
    assert Refund.objects.filter(payment=payment).count() == 0
    assert AuditLog.objects.count() == before


@pytest.mark.parametrize("currency", ("usd", "kwd", "jpy"))
@pytest.mark.parametrize("amount,fee,expected", [
    ("0", "0", True), ("0.01", "0", False), ("0", "0.01", False), ("10", "2", False)])
def test_owes_nothing_sums_plan_and_joining_fee_exactly(money_world, currency, amount, fee, expected):
    from apps.makerspaces.membership_admission_payments import owes_nothing
    row, policy = admission(money_world, currency, amount, fee)
    assert owes_nothing(row, policy) is expected


def test_owes_nothing_planless_free_and_untracked_short_circuits(money_world):
    from apps.makerspaces.membership_admission_payments import owes_nothing
    from apps.makerspaces.models_membership_rules import PaymentMode
    from django.core.exceptions import ValidationError
    w = money_world
    # No plan: only the joining fee counts.
    row, policy = admission(w, "usd", "5", "0")
    row.selected_plan = None
    assert owes_nothing(row, policy) is True
    policy.joining_fee = Decimal("0.01")
    assert owes_nothing(row, policy) is False
    row.delete()  # one open request per applicant
    # A free plan owes nothing even with a positive price and fee.
    row, policy = admission(w, "usd", "10", "2", "Free plan")
    row.selected_plan.payment_mode = PaymentMode.FREE
    assert owes_nothing(row, policy) is True
    row.delete()
    # Untracked charges owe nothing even with a positive price and fee.
    row, policy = admission(w, "usd", "10", "2", "Untracked plan")
    assert owes_nothing(row, policy) is False
    w.space.enabled_features = [f for f in w.space.enabled_features if f != "charges.membership"]
    w.space.save(update_fields=["enabled_features"])
    assert owes_nothing(row, policy) is True
    # A negative sum is unreachable: the plan price refuses negatives at validation.
    row.selected_plan.amount = Decimal("-1")
    with pytest.raises(ValidationError):
        row.selected_plan.full_clean(exclude=["makerspace"])
