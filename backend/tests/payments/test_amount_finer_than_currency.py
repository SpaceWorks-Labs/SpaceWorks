"""Decision 2272 (screens-01b-r2 F4): a stored amount never has a digit its currency cannot pay. No database."""
from decimal import Decimal

import pytest

from apps.admin_api.serializers_membership_plans import MembershipPlanSerializer
from apps.admin_api.serializers_payments import MakerspacePaymentSettingsSerializer
from apps.makerspaces.models import CommunityPolicy, Makerspace, MembershipPlan
from apps.makerspaces.serializers_community import CommunityPolicySerializer
from apps.payments.donations.models import DonationSettings
from apps.payments.donations.serializers_staff import DonationSettingsSerializer
from apps.payments.models import MakerspacePaymentSettings, RefundPolicy
from apps.payments.serializers_refund_policies import RefundPolicySerializer

CASES = [("eur", "1.505", False), ("eur", "1.50", True), ("eur", "1.500", True), ("jpy", "1.5", False),
         ("jpy", "1500", True), ("kwd", "1.505", True)]


@pytest.mark.parametrize("currency,amount,fits", CASES)
@pytest.mark.parametrize("field", ["loan_deposit_amount", "loan_late_fee_per_day", "loan_late_fee_cap"])
def test_loan_amounts(currency, amount, fits, field):
    row = MakerspacePaymentSettings(makerspace=Makerspace(id=1), default_currency=currency)
    data = MakerspacePaymentSettingsSerializer(row, data={field: amount}, partial=True)
    assert data.is_valid() is fits, data.errors
    assert fits or list(data.errors) == [field]


def test_a_new_currency_sent_with_the_amount_decides():
    row = MakerspacePaymentSettings(makerspace=Makerspace(id=1), default_currency="kwd")
    data = MakerspacePaymentSettingsSerializer(
        row, data={"default_currency": "jpy", "loan_deposit_amount": "1.5"}, partial=True)
    assert not data.is_valid() and list(data.errors) == ["loan_deposit_amount"]


@pytest.mark.parametrize("currency,amount,fits", CASES)
def test_volunteer_credit(monkeypatch, currency, amount, fits):
    monkeypatch.setattr(CommunityPolicySerializer, "get_currency", lambda self, policy: currency)
    data = CommunityPolicySerializer(
        CommunityPolicy(makerspace_id=1), data={"volunteer_credit_amount": amount}, partial=True)
    assert data.is_valid() is fits, data.errors


# screens-01b-r3 F1: "0.00" yen was sent, and the form that showed it refused its own text.
SENT = [("jpy", "1500", "1500"), ("jpy", "0", "0"), ("inr", "1500", "1500.00"), ("kwd", "1.5", "1.500"),
        ("kwd", "1.505", "1.505"), ("jpy", "1.505", "1.505")]


@pytest.mark.parametrize("currency,stored,sent", SENT)
def test_amounts_are_sent_with_the_decimals_of_their_currency(monkeypatch, currency, stored, sent):
    amount = Decimal(stored)
    loan = MakerspacePaymentSettings(makerspace=Makerspace(id=1), default_currency=currency, loan_deposit_amount=amount)
    monkeypatch.setattr(MakerspacePaymentSettingsSerializer, "get_effective_mode", lambda self, obj: "unavailable")
    monkeypatch.setattr(MakerspacePaymentSettingsSerializer, "get_test_mode", lambda self, obj: None)
    assert MakerspacePaymentSettingsSerializer(loan).data["loan_deposit_amount"] == sent
    plan = MembershipPlan(id=1, makerspace_id=1, currency=currency, amount=amount, joining_fee=amount)
    shown = MembershipPlanSerializer(plan).data
    assert (shown["amount"], shown["joining_fee"], shown["renewal_amount"]) == (sent, sent, None)
    policy = RefundPolicy(makerspace_id=1, area="event", cancellation_fee=amount)
    assert RefundPolicySerializer(policy, context={"currency": currency}).data["cancellation_fee"] == sent
    monkeypatch.setattr("apps.payments.donations.services.space_currency", lambda space: currency)
    gifts = DonationSettings(makerspace=Makerspace(id=1), suggested_amounts=[stored], minimum_amount=amount)
    data = DonationSettingsSerializer(gifts).data
    assert (data["suggested_amounts"], data["minimum_amount"]) == ([sent], sent)


def test_an_amount_stored_before_the_rule_may_be_sent_back_unchanged():
    row = MakerspacePaymentSettings(
        makerspace=Makerspace(id=1), default_currency="jpy", loan_late_fee_cap=Decimal("1.500"))
    same = MakerspacePaymentSettingsSerializer(row, data={"loan_late_fee_cap": "1.50"}, partial=True)
    assert same.is_valid(), same.errors
    changed = MakerspacePaymentSettingsSerializer(row, data={"loan_late_fee_cap": "1.60"}, partial=True)
    assert not changed.is_valid()
