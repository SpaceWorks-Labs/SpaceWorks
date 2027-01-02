"""unit-scope-3 F4, F6 (decision 2242): the space's money rules belong to whole-space staff.

The cases marked `django_db` need PostgreSQL; the others do not.
"""
from types import SimpleNamespace as NS

import pytest

from apps.makerspaces import member_unit_scope as scope
from apps.makerspaces import settings_authority as authority
from tests.admin_api.unit_scope_3_support import (  # noqa: F401
    A, ACTOR, MONEY, SPACE, forbids, limits, refused, three,
)


def test_one_action_held_for_the_whole_space_is_enough(limits):
    pair = (A.MANAGE_DONATIONS, A.VIEW_FINANCE)
    scope.require_space_wide_any(ACTOR, 7, pair)
    limits.narrow = {A.MANAGE_DONATIONS}
    scope.require_space_wide_any(ACTOR, 7, pair)
    limits.held = {A.MANAGE_DONATIONS}
    assert refused(scope.require_space_wide_any, ACTOR, 7, pair)
    limits.held, limits.narrow = set(pair), set(pair)
    assert refused(scope.require_space_wide_any, ACTOR, 7, pair)


@pytest.mark.parametrize("module,key", [
    ("billing", "billing.tax"), ("charges", "pricing.currency"), ("charges", "charges.enabled"),
    ("loans", "rental_timing"), ("membership", "member_cards.public_verify"),
])
def test_money_and_card_check_settings_are_refused_to_a_limited_space_manager(limits, module, key):
    assert authority.decide(ACTOR, SPACE, module, key, lock=None, grant=None).allowed
    limits.narrow = {A.MANAGE_MAKERSPACE}
    decision = authority.decide(ACTOR, SPACE, module, key, lock=None, grant=None)
    assert not decision.allowed and decision.code == "unit_scope_forbids"


def test_general_settings_are_refused_to_a_limited_space_manager_too(limits):
    """Decision 2252 replaced 2188's "general settings stay open": no whole-space setting at all."""
    for module, key in (("events", "card_designs.approval"), ("inventory", "loan_max_active"),
                        ("notifications", "notifications.timing"), ("events", "reports.event_pdf")):
        limits.narrow = set()
        assert authority.decide(ACTOR, SPACE, module, key, lock=None, grant=None).allowed, key
        limits.narrow = {A.MANAGE_MAKERSPACE}
        decision = authority.decide(ACTOR, SPACE, module, key, lock=None, grant=None)
        assert not decision.allowed and decision.code == "unit_scope_forbids", key


def test_the_general_settings_route_cannot_flip_a_money_switch(limits):
    limits.narrow = {A.MANAGE_MAKERSPACE}
    authority.require_money_switches(ACTOR, SPACE, ["events.id_cards"], ["events.waitlist"])
    assert refused(authority.require_money_switches, ACTOR, SPACE, [], ["charges.enabled"])
    limits.narrow = set()
    authority.require_money_switches(ACTOR, SPACE, [], ["charges.enabled"])


@pytest.mark.django_db(transaction=True)
def test_held_captures_and_disputes_of_another_unit_are_not_listed():
    """backend-B25 L3: narrowed since b25aba025; this keeps it."""
    from apps.payments.models import Payment, PaymentDispute
    world, lead, boss, unlimit = three("us3-dispute", *MONEY, "billing.disputes", modules=("payments",))
    rows = {}
    for key, membership in (("near", world.near), ("far", world.far)):
        payment = Payment.objects.create(makerspace=world.space, subject_type="makerspace_membership", subject_id=membership.pk,
                                         member=membership.user, amount="4.00", currency="usd",
                                         created_by=world.boss, status=Payment.Status.PAID_OFFLINE)
        rows[key] = PaymentDispute.objects.create(
            makerspace=world.space, payment=payment, provider="stripe", provider_dispute_id=f"dp_{key}",
            amount="4.00", currency="usd")
    url = world.url("dispute-list")
    ids = lambda client: {row["id"] for row in client.get(url).json()["results"]}  # noqa: E731
    assert ids(lead) == {rows["near"].pk} and ids(boss) == {row.pk for row in rows.values()}
    assert lead.get(f"{url}/{rows['far'].pk}").status_code == 404
    unlimit()
    assert ids(lead) == {row.pk for row in rows.values()}


def test_the_gst_file_and_the_refund_rules_ask_for_the_whole_space(limits, monkeypatch):
    from apps.payments import views_refund_policies, views_tax
    monkeypatch.setattr(views_tax, "_space", lambda *args, **kwargs: SPACE)
    limits.narrow = {A.VIEW_FINANCE, A.MANAGE_MAKERSPACE}
    request = NS(user=ACTOR, query_params={}, data={})
    assert refused(views_tax.Gstr1JsonView().get, request, 7)
    monkeypatch.setattr(views_refund_policies, "_space", lambda *args, **kwargs: SPACE)
    assert refused(views_refund_policies._write_space, request, 7)
    limits.narrow = set()
    assert views_refund_policies._write_space(request, 7) is SPACE


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("name,extra", [
    ("billing-tax", {}), ("refund-policy-detail", {"area": "events"}), ("pricing-currency", {}),
])
def test_space_money_settings_refuse_a_limited_lead_only(name, extra):
    world, lead, boss, unlimit = three("us3-set", *MONEY, "billing.tax", modules=("payments",))
    url = world.url(name, **extra)
    current = {} if name == "refund-policy-detail" else boss.get(url).json()
    assert forbids(lead.put(url, current, format="json"))
    assert not forbids(boss.put(url, current, format="json"))
    unlimit()
    assert not forbids(lead.put(url, current, format="json"))


@pytest.mark.django_db(transaction=True)
def test_the_gst_file_is_whole_space():
    world, lead, boss, unlimit = three("us3-gst", *MONEY, "billing.tax")
    url = world.url("billing-tax-gstr1-json") + "?month=2026-11"
    assert forbids(lead.get(url)) and not forbids(boss.get(url))
    unlimit()
    assert not forbids(lead.get(url))


def test_the_account_members_pay_into_asks_for_the_whole_space_before_any_lock(limits, monkeypatch):
    """r2 F1: the billing policy holds the UPI account, the tax id and the receipt numbering."""
    from apps.payments import views_billing
    monkeypatch.setattr(views_billing.BillingSettingsView, "_space", lambda self, request, makerspace_id: SPACE)
    monkeypatch.setattr(views_billing.rbac, "scope_by_action", lambda *args, **kwargs: None)
    monkeypatch.setattr(views_billing, "servable_queryset", lambda: None)

    def lock(*args, **kwargs):
        raise LookupError
    monkeypatch.setattr(views_billing, "lock_makerspace_rows", lock)
    patch = views_billing.BillingSettingsView.patch.__wrapped__  # under transaction.atomic: needs no database
    request = NS(user=ACTOR, data={"upi_vpa": "me@upi", "upi_payee_name": "Me"})
    limits.narrow = {A.MANAGE_MAKERSPACE}
    assert refused(patch, views_billing.BillingSettingsView(), request, 7)
    limits.narrow = set()
    with pytest.raises(LookupError):  # whole-space staff get past the gate, to the lock
        patch(views_billing.BillingSettingsView(), request, 7)


@pytest.mark.django_db(transaction=True)
def test_a_limited_lead_cannot_redirect_the_spaces_upi_money():
    from apps.audit.models import AuditLog
    from apps.payments.models import MakerspaceBillingSettings
    world, lead, boss, unlimit = three("us3-upi", *MONEY)
    url = world.url("payment-billing-settings")
    body = {"upi_vpa": "me@upi", "upi_payee_name": "Me"}
    assert lead.get(url).status_code == 200
    assert forbids(lead.patch(url, body, format="json"))
    assert not MakerspaceBillingSettings.objects.filter(makerspace=world.space).exclude(upi_vpa="").exists()
    assert not AuditLog.objects.filter(action="payment.billing_policy_updated", makerspace=world.space).exists()
    saved = boss.patch(url, body, format="json")
    assert saved.status_code == 200, saved.content
    unlimit()
    assert lead.patch(url, body, format="json").status_code == 200
