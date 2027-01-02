"""persona-fx-membership-r2 F1, without a database: what the join form says is what `charge_admission` records."""
from decimal import Decimal as D
from types import SimpleNamespace

import pytest

from apps.makerspaces import membership_admission_payments as payments, membership_admission_pricing as pricing
from apps.makerspaces import membership_plan_policy as policy_module, views_admission
from apps.makerspaces.models import MembershipPlan

SPACE = SimpleNamespace(pk=1)


def policy(plan=None, fee="50.00", **extra):
    return SimpleNamespace(**{
        "joining_fee": D(fee), "joining_fee_currency": "usd", "rejoin_dues_rule": "once", "default_plan": plan,
        "configured": True, "join_mode": "open", "payment_timing": "after_activation", "vouches_required": 0, **extra})


def plan(fee, **extra):
    return MembershipPlan(**{"id": 7, "makerspace_id": 1, "name": "Pro", "amount": D("20.00"), "currency": "usd",
                             "interval": "yearly", "joining_fee": None if fee is None else D(fee), **extra})


def charged(monkeypatch, chosen, base):
    """What the first charge comes to, through the real `charge_admission`."""
    amounts = []
    monkeypatch.setattr("apps.accounts.account_obligations.lock_obligation_owner", lambda user: user)
    monkeypatch.setattr(payments, "charge_tracking_enabled", lambda space, domain: True)
    monkeypatch.setattr(payments, "online_payments_enabled", lambda space, domain: False)
    monkeypatch.setattr("apps.managed_hosting.space_quotas.require_payment_capacity", lambda *args: None)
    monkeypatch.setattr("apps.payments.services.create_payment",
                        lambda **kwargs: amounts.append(kwargs["amount"]) or SimpleNamespace())
    row = SimpleNamespace(user=None, admission_payment_id=None, selected_plan=chosen, makerspace=SPACE, makerspace_id=1,
                          rejoining=False, pk=3, expires_at=None, save=lambda **kwargs: None)
    payments.charge_admission(row, None, base)
    return amounts[0] if amounts else D(0)


@pytest.mark.parametrize("fee, total", [("25.00", "45.00"), ("0.00", "20.00"), (None, "70.00")])
def test_the_joining_quote_equals_the_first_charge(monkeypatch, fee, total):
    chosen, base = plan(fee), policy()
    monkeypatch.setattr(pricing, "settings_for", lambda space: base)
    assert pricing.new_joiner_quote(SPACE, chosen).total == charged(monkeypatch, chosen, base) == D(total)


def test_with_no_plan_named_the_default_plan_is_priced(monkeypatch):
    monkeypatch.setattr(pricing, "settings_for", lambda space: policy(plan("25.00")))
    assert pricing.new_joiner_quote(SPACE).total == D("45.00")
    # Without admission settings the space still charges its plain dues; the ordinary quote covers that.
    monkeypatch.setattr(pricing, "settings_for", lambda space: policy(configured=False))
    assert pricing.new_joiner_quote(SPACE) is None


@pytest.mark.parametrize("base, chosen", [
    (policy(rejoin_dues_rule="never"), plan("25.00")), (policy(), plan("25.00", payment_mode="free"))])
def test_a_fee_nobody_pays_is_not_shown(monkeypatch, base, chosen):
    assert pricing.new_joiner_fee(base, chosen)[0] == 0
    assert charged(monkeypatch, chosen, base) == pricing.admission_quote(SPACE, chosen, D(0), "usd").total


def test_the_public_policy_carries_the_default_plans_own_fee_and_period(monkeypatch):
    base = policy(plan("25.00"))
    for name, value in {"settings_for": lambda space: base, "feature_enabled": lambda space, key: False,
                        "application_schema_for": lambda space, row: None, "join_dimensions": lambda space: [],
                        "plan_policy": lambda space, row, rule: rule}.items():
        monkeypatch.setattr(views_admission, name, value)
    monkeypatch.setattr(views_admission.membership_join_fields, "modes", lambda space, row: {})
    monkeypatch.setattr("apps.makerspaces.membership_join_order.effective_order", lambda space, row: "form_first")
    payload = views_admission.public_admission_payload(SPACE)
    assert (payload["joining_fee"], payload["joining_fee_currency"]) == (D("25.00"), "usd")
    assert payload["default_plan"]["interval"] == "yearly" and payload["default_plan"]["plan_type"]


def test_a_listed_plan_with_no_fee_of_its_own_says_null_beside_a_space_fee(monkeypatch):
    base = policy()
    monkeypatch.setattr("apps.makerspaces.membership_admission_settings.settings_for", lambda space: base)
    monkeypatch.setattr(policy_module, "plan_policy", lambda space, row, rule: rule)
    monkeypatch.setattr("apps.makerspaces.membership_join_order.effective_order", lambda space, row: "form_first")
    fees = policy_module._public_plan_context(SPACE, [plan("0.00"), plan(None, id=8)])["fees"]
    assert fees == {7: None, 8: D("50.00")}
