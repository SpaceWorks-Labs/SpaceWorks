"""All registered charge domains: real subjects, real ledger, zero and provider precision."""
from decimal import Decimal
from types import SimpleNamespace as NS
from uuid import uuid4

import pytest

from apps.audit.models import AuditLog
from apps.payments.availability import CHARGE_DOMAINS, SUBJECT_DOMAINS, charge_tracking_enabled
from apps.payments.models import Payment, PaymentDocument
from apps.payments.money import to_provider_minor_units
from apps.payments.pricing.charging import raise_priced
from apps.payments.pricing.components import Component
from apps.payments.pricing.quotes import Quote, line
from tests.payments.money_subject_cx11b_p2 import subject
from tests.payments.pricing.helpers import pricing_space

pytestmark = [pytest.mark.django_db, pytest.mark.area_payments_ledger]
DOMAIN_CASES = {"loans", "machines", "bookings", "events", "membership", "shop", "donations"}


@pytest.fixture
def money_world(db, ensure_global_pii_write_fence, request):
    """Seed after the real PII fence and inside this case's rollback boundary.

    Module scope ran before tests/conftest.py's fence/bootstrap and settings
    fixtures (r1: 195 setup errors). Rows and settings must also be isolated
    between currencies; never bypass the production fence to share a world.
    """
    lane = request.module.__name__.rsplit(".", 1)[-1].removeprefix("test_").removesuffix("_census_D05")[:20]  # the slug column is 50 chars; long importing module names must not overflow it
    # Warm orchestration slots may retain an earlier run's fixture slug.
    space, actor = pricing_space("census-d05-" + lane + "-" + uuid4().hex[:10], "billing.documents")
    subjects = {domain: subject(space, domain) for domain in CHARGE_DOMAINS}
    return NS(space=space, actor=actor, subjects=subjects)


def priced(domain, currency, amount):
    return Quote(domain=domain, currency=currency, mode="paid", lines=(
        line(Component("D05", "Census price", "item"), currency=currency, quantity=1,
             unit_amount=Decimal(amount), rate_source="census"),))


def raise_domain(world, domain, currency, amount):
    kind, row, payer = world.subjects[domain]
    current = priced(domain, currency, amount)
    return raise_priced(current, makerspace=world.space, subject_type=kind, subject_id=row.pk,
        member=payer, created_by=world.actor, target=row), current


def test_subject_and_domain_registries_have_no_unclassified_currency_path():
    assert set(Payment.SubjectType.values) == set(SUBJECT_DOMAINS)
    assert set(SUBJECT_DOMAINS.values()) == set(CHARGE_DOMAINS) == DOMAIN_CASES


@pytest.mark.parametrize("domain", CHARGE_DOMAINS)
@pytest.mark.parametrize("currency,raw,expected,minor", [
    ("usd", "1.235", "1.24", 124), ("kwd", "1.235", "1.24", 1240), ("jpy", "9.500", "10", 10),
])
def test_real_ledger_keeps_rounded_amount_currency_snapshot_and_one_audit(money_world, domain,
                                                                       currency, raw, expected, minor):
    w = money_world
    before = AuditLog.objects.count()
    payment, current = raise_domain(w, domain, currency, raw)
    payment.refresh_from_db()
    assert (payment.status, payment.provider, payment.amount, payment.currency) == (
        "pending", "unclaimed", Decimal(expected), currency)
    assert payment.pricing_snapshot == current.to_snapshot()
    assert current.total == payment.amount
    assert Payment.objects.filter(makerspace=w.space).count() == 1
    # services.create_payment issues a bill; documents._issue audits that row too.
    assert list(AuditLog.objects.order_by("pk").values_list("action", flat=True)[before:]) == [
        "payment.created", "payment.document_issued"]
    assert list(PaymentDocument.objects.filter(payment=payment).values_list("kind", "amount", "currency")) == [
        ("bill", Decimal(expected), currency)]
    assert to_provider_minor_units(payment.amount, payment.currency) == minor


@pytest.mark.parametrize("domain", CHARGE_DOMAINS)
@pytest.mark.parametrize("currency", ("usd", "kwd", "jpy"))
def test_zero_priced_charge_writes_no_payment_and_one_free_audit(money_world, domain, currency):
    before = AuditLog.objects.count()
    payment, _ = raise_domain(money_world, domain, currency, "0")
    assert payment is None
    assert Payment.objects.filter(makerspace=money_world.space).count() == 0
    assert list(AuditLog.objects.order_by("pk").values_list("action", flat=True)[before:]) == ["charge.free_by_pricing"]
    from django.core.exceptions import ValidationError
    from apps.payments.services import create_payment
    kind, row, payer = money_world.subjects[domain]
    with pytest.raises(ValidationError) as refused:
        create_payment(makerspace=money_world.space, subject_type=kind, subject_id=row.pk, member=payer,
                       amount=Decimal(0), currency=currency, created_by=money_world.actor)
    assert refused.value.message_dict == {"__all__": [
        "Constraint \u201cpayment_amount_positive\u201d is violated."]}
    assert Payment.objects.filter(makerspace=money_world.space).count() == 0
    assert AuditLog.objects.count() == before + 1


@pytest.mark.parametrize("domain", CHARGE_DOMAINS)
@pytest.mark.parametrize("master,enabled", [(False, False), (False, True), (True, False), (True, True)])
def test_tracking_requires_both_switches_and_never_rail_credentials(monkeypatch, domain, master, enabled):
    from apps.payments import availability
    def feature(space, key):
        assert key in {"charges.enabled", "charges." + domain}
        return master if key == "charges.enabled" else enabled
    def forbidden(*args):
        raise AssertionError("Debt tracking cannot consult a rail module or provider credentials")
    monkeypatch.setattr(availability, "feature_enabled", feature)
    monkeypatch.setattr(availability, "module_enabled", forbidden)
    monkeypatch.setattr(availability, "resolve_payment_source", forbidden)
    assert charge_tracking_enabled(object(), domain) is (master and enabled)
