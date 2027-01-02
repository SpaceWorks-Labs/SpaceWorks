"""FEAT-RENEWAL: the per-plan payment mode, enforced server-side, with and without the online rail."""
from datetime import datetime, timedelta, UTC
from decimal import Decimal
from importlib import import_module

import pytest
from django.apps import apps as django_apps
from rest_framework import serializers

from apps.makerspaces import membership_payments
from apps.makerspaces.membership_plan_services import create_term, run_membership_renewals
from apps.makerspaces.membership_term_charges import raise_term_start
from apps.makerspaces.models import MembershipPlan
from apps.payments import offline_claims
from apps.payments.models import ManualSettlement, Payment
from tests.makerspaces.test_membership_plans import member
from tests.return_helpers import make_member, make_space

pytestmark = pytest.mark.django_db(transaction=True)
MODES = ("free", "online_or_hand", "hand_only")


def setup(slug, mode, *, amount="10.00"):
    space = make_space(slug)
    space.enabled_modules = sorted(set(space.enabled_modules) | {"membership", "member_accounts"})
    space.enabled_features = sorted(set(space.enabled_features) | {"membership.auto_renew", "charges.enabled", "charges.membership"})
    space.save()
    manager = make_member(f"{slug}-manager", space)
    membership = member(f"{slug}-person", space)
    plan = MembershipPlan.objects.create(
        makerspace=space, name="Monthly", interval="custom_days", custom_days=30, amount=Decimal(amount),
        currency="usd", auto_renew=True, renewal_open_days=14, payment_mode=mode,
        payment_instructions="Pay the desk or UPI." if mode == "hand_only" else "",
    )
    term = create_term(manager, membership, plan, starts_at=datetime(2026, 10, 21, 12, tzinfo=UTC), price=plan.amount)
    return space, manager, membership, plan, term


@pytest.fixture
def rail(monkeypatch):
    """`rail(True)` pretends a configured online rail exists; `scheduled` records the checkouts put behind charges."""
    scheduled = []
    monkeypatch.setattr(membership_payments, "_schedule_checkout", lambda payment: scheduled.append(payment.pk))

    def set_rail(on):
        monkeypatch.setattr("apps.payments.availability.online_payments_enabled", lambda *a, **k: on)
    set_rail.scheduled = scheduled
    return set_rail


@pytest.mark.parametrize("on", [True, False])
@pytest.mark.parametrize("mode", MODES)
def test_term_start_charge_follows_mode_and_rail(rail, mode, on):
    rail(on)
    _, manager, _, _, term = setup(f"tsc-{mode}-{on}", mode)
    payment = raise_term_start(manager, term)
    if mode == "free":
        assert payment is None and not Payment.objects.exists()
        return
    assert payment.status == "pending" and payment.amount == Decimal("10.00")
    # The debt is recorded either way; only an online_or_hand plan with a rail gets a checkout.
    assert (payment.pk in rail.scheduled) is (mode == "online_or_hand" and on)


@pytest.mark.parametrize("on", [True, False])
@pytest.mark.parametrize("mode", MODES)
def test_renewal_charge_follows_mode_and_rail(rail, monkeypatch, mode, on):
    rail(on)
    _, _, _, _, term = setup(f"ren-{mode}-{on}", mode)
    checkouts = []
    monkeypatch.setattr("apps.payments.services.create_checkout_url", lambda payment_id, actor=None: checkouts.append(payment_id))
    run_membership_renewals(now=term.ends_at - timedelta(days=7))
    charged = Payment.objects.filter(subject_type="membership_term", subject_id=term.pk)
    assert charged.exists() is (mode != "free")
    assert bool(checkouts) is (mode == "online_or_hand" and on)


def test_central_checkout_refuses_a_hand_only_plan_even_with_a_rail(rail):
    from apps.payments.services import create_checkout_url
    from apps.payments.stripe_client import PaymentsUnavailable
    rail(True)
    _, manager, _, _, term = setup("central", "hand_only")
    payment = raise_term_start(manager, term)
    with pytest.raises(PaymentsUnavailable):
        create_checkout_url(payment.pk, actor=manager)


def test_hand_only_claim_is_confirmed_through_a_manual_settlement_with_no_rail(rail):
    rail(False)
    space, manager, membership, _, term = setup("handonly", "hand_only")
    payment = raise_term_start(manager, term)
    claim = offline_claims.submit_claim(payment, claimant=membership.user, reference="UTR123456789",
                                        paid_on=datetime.now(UTC).date())
    offline_claims.confirm_claim(actor=manager, makerspace_id=space.pk, claim_id=claim.pk)
    payment.refresh_from_db()
    assert payment.status == "paid_offline"
    receipt = ManualSettlement.objects.get(payment=payment)
    assert receipt.reference == "UTR123456789" and receipt.method == "upi"


def test_free_plan_forces_every_charge_to_zero(rail):
    rail(True)
    _, manager, _, plan, term = setup("freeforce", "free", amount="0")
    plan.renewal_amount = Decimal("5.00")  # a legacy value the mode must override
    plan.save()
    assert raise_term_start(manager, term) is None
    run_membership_renewals(now=term.ends_at - timedelta(days=7))
    assert not Payment.objects.exists()
    assert create_term(manager, term.membership, plan, starts_at=term.ends_at).price == 0


def test_serializer_rules_for_free_and_hand_only():
    from apps.admin_api.serializers_membership_plan_rules import _validate_payment_mode
    values = {"payment_mode": "free", "amount": Decimal("1"), "payment_instructions": ""}.get
    with pytest.raises(serializers.ValidationError):
        _validate_payment_mode(values, None, None)
    values = {"payment_mode": "hand_only", "payment_instructions": "  "}.get
    with pytest.raises(serializers.ValidationError):
        _validate_payment_mode(values, None, None)
    _validate_payment_mode({"payment_mode": "hand_only", "payment_instructions": "Pay at the desk"}.get, None, None)
    _validate_payment_mode({"payment_mode": "free"}.get, None, None)


def test_migration_maps_existing_plans_to_the_mode_they_already_behave_as():
    space = make_space("mapmodes")
    kw = dict(makerspace=space, interval="monthly")
    free = MembershipPlan.objects.create(name="Free", amount=0, joining_fee=0, **kw)
    paid = MembershipPlan.objects.create(name="Paid", amount=5, **kw)
    renewal_only = MembershipPlan.objects.create(name="Renew", amount=0, renewal_amount=3, joining_fee=0, **kw)
    inherits_fee = MembershipPlan.objects.create(name="Fee", amount=0, joining_fee=None, **kw)
    MembershipPlan.objects.update(payment_mode="online_or_hand")
    space.membership_dues_amount = Decimal("20")
    space.save()
    import_module("apps.makerspaces.migrations.0159_plan_payment_mode_renewal_conditions").map_modes(django_apps, None)
    modes = {plan.name: MembershipPlan.objects.get(pk=plan.pk).payment_mode for plan in (free, paid, renewal_only, inherits_fee)}
    assert modes == {"Free": "free", "Paid": "online_or_hand", "Renew": "online_or_hand", "Fee": "online_or_hand"}
