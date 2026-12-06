"""Collection sheets preserve receipt numbering's Payment-before-space lock order."""
from threading import Event

import pytest
from django.db import connection
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.managed_hosting.extra_quotas import extra_used
from apps.payments.collection_sheet import record_sheet
from apps.payments.models import ManualSettlement, Payment, PaymentDocument
from apps.payments.reconciliation import reconcile_payments
from tests.limits_0120.creator_races_cx7 import race_creators
from tests.payments.test_collection_sheet_cx9_wp5r3a import KEY, row, setup

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_payments_ledger]


def test_sheet_and_single_settlement_keep_payment_before_numbering_lock_order():
    if connection.vendor != "postgresql":
        pytest.skip("Requires PostgreSQL independent connections")
    s = setup(limit=1)
    s.space.enabled_features += ["billing.documents"]
    s.space.save(update_fields=["enabled_features"])
    payment_locked, sheet_started = Event(), Event()
    observed = {}

    def single_lock(execute, sql, params, many, context):
        result = execute(sql, params, many, context)
        if "PAYMENTS_PAYMENT" in sql.upper() and "FOR UPDATE" in sql.upper() and not payment_locked.is_set():
            payment_locked.set()
            assert sheet_started.wait(timeout=15), "The sheet did not reach admission"
        return result

    def sheet_lock(execute, sql, params, many, context):
        upper = sql.upper()
        if "PAYMENTS_PAYMENT" in upper and "FOR UPDATE" in upper:
            sheet_started.set()  # Correct order: wait for the payment before taking the space.
        result = execute(sql, params, many, context)
        if "MAKERSPACES_MAKERSPACE" in upper and "FOR UPDATE" in upper:
            sheet_started.set()  # Old order: space is held while the payment is still locked.
        return result

    def create(index):
        if index == 0:
            with connection.execute_wrapper(single_lock):
                reconcile_payments(actor=s.actor, makerspace_id=s.space.pk, payment_ids=[s.payment.pk],
                    target_status=Payment.Status.PAID_OFFLINE,
                    settlement={"method": "cash", "reference": "CX9 single", "received_at": timezone.now()})
        else:
            assert payment_locked.wait(timeout=15), "The ordinary settlement did not lock its payment"
            with connection.execute_wrapper(sheet_lock):
                observed["sheet"] = record_sheet(actor=s.actor, space=s.space, rows=[row(s.payment)])

    assert race_creators(create) == [(201, "created"), (201, "created")]
    assert observed["sheet"]["summary"] == {
        "rows": 1, "recorded": 0, "awaiting_confirmation": 0, "failed": 1,
    }
    assert [(r["payment_id"], r["outcome"], r["code"]) for r in observed["sheet"]["results"]] == [
        (s.payment.pk, "failed", "payment_terminal"),
    ]
    assert Payment.objects.get(pk=s.payment.pk).status == "paid_offline"
    assert ManualSettlement.objects.get(payment=s.payment).reference == "CX9 single"
    assert PaymentDocument.objects.filter(payment=s.payment, kind="receipt").count() == 1
    assert AuditLog.objects.filter(makerspace=s.space, action="payment.paid_offline").count() == 1
    assert AuditLog.objects.get(makerspace=s.space, action="payment.collection_sheet_recorded").meta == observed["sheet"]["summary"]
    assert extra_used(s.space, KEY) == 1
