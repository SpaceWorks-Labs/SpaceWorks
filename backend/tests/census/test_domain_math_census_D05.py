"""Real settings/credits with the domain's own fee and snapshot functions."""
from decimal import Decimal
from types import SimpleNamespace as NS

import pytest
from rest_framework.exceptions import ValidationError

from apps.audit.models import AuditLog
from apps.events.passes import pass_quote
from apps.events.service_payments import registration_snapshot
from apps.hardware_requests import loan_charges_damage
from apps.makerspaces import volunteer_credit
from apps.makerspaces.models import VolunteerCredit
from apps.payments.donations.gates import DonationRefused
from apps.payments.donations.services import clean_amount
from apps.payments.models import MakerspacePaymentSettings
from tests.census.test_ledger_census_D05 import money_world as money_world

pytestmark = [pytest.mark.django_db, pytest.mark.area_payments_ledger]


@pytest.fixture
def credit_world(money_world):
    from apps.makerspaces.module_install import install_module
    install_module(money_world.space, "membership")
    money_world.space.refresh_from_db()
    money_world.space.enabled_features = sorted(set(money_world.space.enabled_features) | {
        "membership.volunteer_credit"})
    money_world.space.save(update_fields=["enabled_features"])
    return money_world


def currency_for(world, currency):
    settings = MakerspacePaymentSettings.for_makerspace(world.space)
    settings.default_currency = currency
    settings.save()


@pytest.mark.parametrize("currency,raw,expected", [("usd", "1.235", "1.24"),
    ("kwd", "1.235", "1.24"), ("jpy", "9.500", "10"), ("usd", "0", "0"),
    ("kwd", "0", "0"), ("jpy", "0", "0")])
def test_pass_registration_and_damage_quotes_obey_settings_currency(money_world, currency, raw, expected):
    w = money_world
    currency_for(w, currency)
    series = NS(pk=1, title="Series", makerspace=w.space)
    result = pass_quote(series, NS(pk=1, name="Pass", amount=Decimal(raw)))
    assert (result.total, result.currency) == (Decimal(expected), currency)
    registration = w.subjects["events"][1]
    registration.quoted_amount, registration.discount_amount = Decimal(raw), Decimal(0)
    snapshot = registration_snapshot(registration)
    assert (Decimal(snapshot["total"]), snapshot["currency"]) == (Decimal(expected), currency)
    accountability = NS(pk=1, makerspace=w.space, request_item_id=None, quantity=1,
                        issue_type="damaged", request=w.subjects["loans"][1])
    damage = loan_charges_damage._quote(accountability, Decimal(raw), (Decimal(raw), "default"), None)
    assert (damage.total, damage.currency) == (Decimal(expected), currency)
    assert [(entry.component, entry.subject_type, entry.net) for entry in damage.lines] == [
        ("damage", "loan_damage", Decimal(expected))]


@pytest.mark.parametrize("currency,raw", [("usd", "0.001"), ("kwd", "0.255"), ("jpy", "0.5")])
def test_damage_precision_validator_refuses_subminor_fee(money_world, currency, raw):
    currency_for(money_world, currency)
    with pytest.raises(ValidationError) as refused:
        loan_charges_damage._require_currency_precision(NS(makerspace=money_world.space), Decimal(raw))
    # _require_currency_precision raises a scalar ErrorDetail under amount.
    assert (refused.value.status_code, refused.value.get_codes()) == (400, {"amount": "invalid"})


@pytest.mark.parametrize("currency,valid,invalid", [("usd", "1.25", "1.235"),
    ("kwd", "1.25", "1.255"), ("jpy", "10", "10.5")])
def test_donation_amount_requires_positive_currency_precision(money_world, currency, valid, invalid):
    currency_for(money_world, currency)
    before = AuditLog.objects.count()
    assert clean_amount(money_world.space, valid) == Decimal(valid)
    for raw, code in [("0", "amount_below_minimum"), (invalid, "amount_invalid")]:
        with pytest.raises(DonationRefused) as refused:
            clean_amount(money_world.space, raw)
        assert (refused.value.status_code, refused.value.detail["code"], refused.value.detail["field"]) == (
            400, code, "amount")
    assert AuditLog.objects.count() == before


# 1290 sweep: prove purchase unit-cost rounding, exact expense totals and zero refusal; backend/apps/procurement/services_bought.py:84-102
@pytest.mark.parametrize("currency,amount,unit_cost", [
    ("usd", "2.47", "1.24"), ("kwd", "2.47", "1.24"), ("jpy", "19", "10"),
])
def test_mark_bought_rounds_unit_cost_and_preserves_expense_total(currency, amount, unit_cost):
    from apps.makerspaces.models import MakerspaceMembership
    from apps.payments.models import Payment
    from apps.payments.models_ledger_entries import LedgerEntry
    from apps.procurement.models import ToBuyItem
    from apps.procurement.services_bought import mark_bought
    from tests.procurement.test_mark_bought import space_with
    from tests.return_helpers import make_member

    space = space_with("census-d05-bought")
    actor = make_member("census-d05-buyer", space, MakerspaceMembership.Role.INVENTORY_MANAGER)
    item = ToBuyItem.objects.create(makerspace=space, kind="hardware", name="Glue", quantity=2)
    expenses = LedgerEntry.objects.filter(makerspace=space)
    audits = AuditLog.objects.filter(makerspace=space).order_by("pk")
    before = list(audits.values_list("pk", flat=True))

    with pytest.raises(ValidationError) as refused:
        mark_bought(actor, item, amount=Decimal(0), currency=currency, method="cash")
    assert (refused.value.status_code, refused.value.get_codes()) == (400, {"amount": "invalid"})
    item.refresh_from_db()
    assert (item.status, item.actual_unit_cost, item.purchaser_id) == ("requested", None, None)
    assert expenses.count() == 0
    assert list(audits.values_list("pk", flat=True)) == before

    mark_bought(actor, item, amount=Decimal(amount), currency=currency, method="cash")
    item.refresh_from_db()
    assert (item.status, item.actual_unit_cost, item.purchaser_id) == ("received", Decimal(unit_cost), actor.pk)
    assert list(expenses.values_list("kind", "domain", "category", "amount", "currency", "source_kind", "source_id")) == [
        ("expense", "inventory", "to_buy", Decimal(amount), currency, "procurement.to_buy", str(item.pk))]
    assert Payment.objects.filter(makerspace=space).count() == 0
    assert list(audits.exclude(pk__in=before).values_list("action", "actor_id")) == [
        ("ledger.expense_recorded", actor.pk), ("procurement.bought", actor.pk)]


@pytest.mark.parametrize("currency,kind,expected", [("usd", "discount", "7"),
    ("kwd", "discount", "7"), ("jpy", "discount", "7"),
    ("usd", "free_days", "6.67"), ("kwd", "free_days", "6.67"), ("jpy", "free_days", "7")])
def test_volunteer_credit_rounds_days_and_never_applies_foreign_money(credit_world, currency, kind, expected):
    w = credit_world
    person = w.subjects["membership"][2]
    matching = VolunteerCredit.objects.create(makerspace=w.space, member=person, kind=kind,
        amount=Decimal(3) if kind == "discount" else 0, days=1 if kind == "free_days" else 0,
        currency=currency, created_by=w.actor)
    other = "jpy" if currency != "jpy" else "kwd"
    foreign = VolunteerCredit.objects.create(makerspace=w.space, member=person, kind="discount",
        amount=100, currency=other, created_by=w.actor)
    before = AuditLog.objects.count()
    net, used = volunteer_credit.reduce_charge(w.space, person, Decimal(10), currency, term_days=3)
    assert (net, used) == (Decimal(expected), [(matching.pk, Decimal(10) - Decimal(expected))])
    foreign.refresh_from_db()
    assert (foreign.status, foreign.applied_payment_id, foreign.applied_amount) == ("available", None, None)
    assert VolunteerCredit.objects.filter(makerspace=w.space).count() == 2
    assert AuditLog.objects.count() == before
    assert volunteer_credit.reduce_charge(w.space, person, Decimal(0), currency, term_days=3) == (Decimal(0), [])
