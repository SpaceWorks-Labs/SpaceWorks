"""Shared pricing/charge contract: precision, frozen snapshots, stale digest, zero debt."""
from decimal import Decimal

import pytest
from django.core.exceptions import ValidationError
from django.db import DatabaseError, transaction

from apps.audit.models import AuditLog
from apps.payments.models import Payment
from apps.payments.pricing import quote, verify_digest
from apps.payments.pricing.charging import raise_priced
from apps.payments.pricing.errors import PriceChanged
from tests.payments.pricing.helpers import pricing_space, rate
from tests.return_helpers import make_accepted_request, make_product

pytestmark = [pytest.mark.django_db, pytest.mark.area_payments_ledger]


@pytest.mark.parametrize("currency,raw,expected", [("usd", "9.995", "10.00"),
    ("jpy", "9.500", "10"), ("kwd", "1.234", "1.23")])
def test_quote_charge_snapshot_and_provider_precision_agree(currency, raw, expected):
    space, actor = pricing_space("wp5-kernel-precision", default_currency=currency)
    product = make_product(space)
    request = make_accepted_request(space, product, 1)
    rate(space, "loans", rental_per_day=raw)
    priced = quote(space, "loans", params={"items": [(product, 1)], "days": 1, "components": ["rental"]})
    assert (priced.total, priced.currency) == (Decimal(expected), currency)
    payment = raise_priced(priced, makerspace=space, subject_type="loan_rental", subject_id=request.pk,
        member=request.requester, created_by=actor, target=request)
    assert (payment.amount, payment.currency, payment.pricing_snapshot) == (
        Decimal(expected), currency, priced.to_snapshot())
    original = payment.pricing_snapshot
    payment.pricing_snapshot = {"total": "999"}
    with pytest.raises(ValidationError, match="pricing snapshot is immutable"):
        payment.save()
    with pytest.raises(DatabaseError), transaction.atomic():
        Payment.objects.filter(pk=payment.pk).update(pricing_snapshot={"total": "999"})
    payment.refresh_from_db()
    assert payment.pricing_snapshot == original


def test_stale_digest_refuses_before_any_debt_and_free_quote_leaves_no_payment():
    space, actor = pricing_space("wp5-stale-kernel")
    product = make_product(space)
    request = make_accepted_request(space, product, 1)
    params = {"items": [(product, 1)], "days": 1, "components": ["rental"]}
    rate(space, "loans", rental_per_day="9.99")
    original = quote(space, "loans", params=params)
    rate(space, "loans", rental_per_day="10.00")
    current = quote(space, "loans", params=params)
    with pytest.raises(PriceChanged) as refused:
        verify_digest(current, original.digest)
    assert (refused.value.status_code, refused.value.detail["code"]) == (409, "price_changed")
    assert Payment.objects.filter(makerspace=space).count() == 0
    assert verify_digest(current, current.digest) == current
    rate(space, "loans", mode="free")
    free = quote(space, "loans", params=params)
    assert free.total == Decimal("0")
    assert raise_priced(free, makerspace=space, subject_type="loan_rental", subject_id=request.pk,
        member=request.requester, created_by=actor, target=request) is None
    assert Payment.objects.filter(makerspace=space).count() == 0
    assert AuditLog.objects.filter(makerspace=space, action="payment.created").count() == 0
