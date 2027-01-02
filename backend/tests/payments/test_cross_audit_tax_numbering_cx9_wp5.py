"""Tax insert-only guards and gapless FY numbering under rollback and contention."""
from datetime import date, datetime, timezone as dt_timezone
from decimal import Decimal
from zoneinfo import ZoneInfo

import pytest
from django.core.exceptions import ValidationError
from django.db import DatabaseError, connection, transaction

from apps.audit.models import AuditLog
from apps.payments.models import ManualSettlement, Payment, PaymentDocument
from apps.payments.reconciliation import mark_offline
from apps.payments.services import create_payment
from apps.payments.tax.models_tax import DocumentNumberCounter, MakerspaceTaxSettings
from tests.l5_local.helpers import dues, setup, switch
from tests.limits_0120.creator_races_cx7 import race_creators
from tests.payments.money_subject_cx11b_p2 import subject
from tests.return_helpers import settlement_details

pytestmark = [pytest.mark.django_db, pytest.mark.area_payments_ledger]


@pytest.mark.parametrize("mutation", [None, {}, {"rate_bps": 9999}])
def test_tax_snapshot_cannot_be_rewritten_through_model_or_bulk_update(mutation):
    space, actor, _payer = setup("wp5-tax-immutable", "billing.tax")
    MakerspaceTaxSettings.objects.create(makerspace=space, mode="single", tax_name="VAT",
                                         rate_bps=1800, prices_include_tax=False)
    kind, row, payer = subject(space, "membership")
    payment = create_payment(makerspace=space, subject_type=kind, subject_id=row.pk, member=payer,
                             amount=Decimal("100"), currency="inr", created_by=actor)
    frozen = Payment.objects.filter(pk=payment.pk).values().get()
    assert (payment.amount, payment.tax_snapshot["figures"]["tax"]) == (Decimal("118"), "18.00")
    payment.tax_snapshot = mutation
    with pytest.raises(ValidationError, match="A charge's tax snapshot is immutable"):
        payment.save()
    with pytest.raises(DatabaseError, match="a charge tax snapshot is immutable"), transaction.atomic():
        Payment.objects.filter(pk=payment.pk).update(tax_snapshot=mutation)
    assert Payment.objects.filter(pk=payment.pk).values().get() == frozen
    switch(space, "billing.tax", on=False)
    mark_offline(Payment.objects.get(pk=payment.pk), actor, settlement_details(reference="WP5-FROZEN-TAX"))
    document = PaymentDocument.objects.get(payment=payment, kind="receipt")
    assert (document.amount, document.tax_breakdown["figures"]["tax"], document.tax_breakdown["rate_bps"]) == (
        Decimal("118"), "18.00", 1800)
    assert Payment.objects.get(pk=payment.pk).tax_snapshot == frozen["tax_snapshot"]


def test_failed_receipt_transaction_returns_its_number_and_cash_receipt_to_the_pool():
    space, actor, payer = setup("wp5-number-rollback", "billing.fy_receipts")
    payment = dues(space, payer, provider="unclaimed")
    before = list(AuditLog.objects.order_by("pk").values())
    with pytest.raises(RuntimeError, match="abort settlement"), transaction.atomic():
        mark_offline(payment, actor, settlement_details(reference="WP5-ROLLBACK"))
        assert PaymentDocument.objects.get(payment=payment, kind="receipt").sequence == 1
        raise RuntimeError("abort settlement")
    assert Payment.objects.get(pk=payment.pk).status == "pending"
    assert ManualSettlement.objects.filter(payment=payment).count() == 0
    assert PaymentDocument.objects.filter(payment=payment).count() == 0
    assert DocumentNumberCounter.objects.filter(makerspace=space).count() == 0
    assert list(AuditLog.objects.order_by("pk").values()) == before
    mark_offline(Payment.objects.get(pk=payment.pk), actor, settlement_details(reference="WP5-COMMIT"))
    document = PaymentDocument.objects.get(payment=payment, kind="receipt")
    assert (document.number_series, document.sequence) == ("receipt", 1)
    assert DocumentNumberCounter.objects.get(makerspace=space, series="receipt").next_number == 2
    assert ManualSettlement.objects.get(payment=payment).reference == "WP5-COMMIT"
    assert AuditLog.objects.filter(makerspace=space, action="payment.document_issued").count() == 1


def test_receipt_fy_changes_at_space_local_midnight_without_renumbering_history(monkeypatch):
    space, actor, payer = setup("wp5-number-local-fy", "billing.fy_receipts")
    space.timezone = "Asia/Kolkata"
    space.financial_year_start_month = 4
    space.save(update_fields=["timezone", "financial_year_start_month"])
    before = datetime(2026, 3, 31, 18, 29, 59, tzinfo=dt_timezone.utc)
    after = datetime(2026, 3, 31, 18, 30, tzinfo=dt_timezone.utc)
    documents = []
    for index, now in enumerate((before, after, after)):
        monkeypatch.setattr("apps.payments.numbering_fy.local_now", lambda _space, now=now: now.astimezone(ZoneInfo(_space.timezone)))
        payment = dues(space, payer, provider="unclaimed")
        mark_offline(payment, actor, settlement_details(reference=f"WP5-FY-{index}"))
        documents.append(PaymentDocument.objects.get(payment=payment, kind="receipt"))
    assert [(row.fy_start, row.sequence, row.number) for row in documents] == [
        (date(2025, 4, 1), 1, "R25-26/0001"), (date(2026, 4, 1), 1, "R26-27/0001"),
        (date(2026, 4, 1), 2, "R26-27/0002")]
    assert list(DocumentNumberCounter.objects.filter(makerspace=space).order_by("fy_start").values_list("next_number", flat=True)) == [2, 3]
    assert list(PaymentDocument.objects.filter(makerspace=space).order_by("pk").values_list("number", flat=True)) == [row.number for row in documents]


@pytest.mark.django_db(transaction=True)
def test_simultaneous_first_receipts_allocate_two_distinct_gapless_numbers():
    if connection.vendor != "postgresql":
        pytest.skip("Requires PostgreSQL row locks")
    space, actor, payer = setup("wp5-number-race", "billing.fy_receipts")
    payments = [dues(space, payer, provider="unclaimed") for _ in range(2)]
    def settle(index):
        mark_offline(payments[index], actor, settlement_details(reference=f"WP5-PARALLEL-{index}"))
    assert race_creators(settle) == [(201, "created"), (201, "created")]
    receipts = PaymentDocument.objects.filter(makerspace=space, kind="receipt")
    assert list(receipts.order_by("sequence").values_list("sequence", flat=True)) == [1, 2]
    assert set(receipts.values_list("payment_id", flat=True)) == {row.pk for row in payments}
    assert receipts.values("number").distinct().count() == 2
    assert DocumentNumberCounter.objects.get(makerspace=space, series="receipt").next_number == 3
    assert ManualSettlement.objects.filter(payment__makerspace=space).count() == 2
    assert AuditLog.objects.filter(makerspace=space, action="payment.document_issued").count() == 2
    assert AuditLog.objects.filter(makerspace=space, action="billing.fy_receipts_enabled").count() == 1
