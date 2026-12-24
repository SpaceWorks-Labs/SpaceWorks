"""Decision 2272 (screens-01b-r2 F4): a stored amount never has a digit its currency cannot pay. No database."""
import pytest

from apps.admin_api.serializers_payments import MakerspacePaymentSettingsSerializer
from apps.makerspaces.models import CommunityPolicy, Makerspace
from apps.makerspaces.serializers_community import CommunityPolicySerializer
from apps.payments.models import MakerspacePaymentSettings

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
