"""Collection sheets and single settlements use the same tenant-first lock order."""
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


def test_sheet_and_single_settlement_lock_tenant_before_payment():
    if connection.vendor != "postgresql":
        pytest.skip("Requires PostgreSQL independent connections")
    s = setup(limit=1)
    s.space.enabled_features += ["billing.documents"]
    s.space.save(update_fields=["enabled_features"])
    payment_locked, sheet_started = Event(), Event()
    observed = {}
    locks = {"single": [], "sheet": []}

    def capture(writer, sql):
        if "FOR UPDATE" not in sql and "FOR NO KEY UPDATE" not in sql:
            return None
        for table in ("makerspaces_makerspace", "payments_payment"):
            if f'FROM "{table}"' in sql:
                locks[writer].append(table)
                return table
        return None

    def single_lock(execute, sql, params, many, context):
        target = capture("single", sql)
        result = execute(sql, params, many, context)
        if target == "payments_payment" and not payment_locked.is_set():
            payment_locked.set()
            assert sheet_started.wait(timeout=15), "The sheet did not reach admission"
        return result

    def sheet_lock(execute, sql, params, many, context):
        if capture("sheet", sql) == "makerspaces_makerspace":
            sheet_started.set()
        return execute(sql, params, many, context)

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
    for trace in locks.values():
        assert list(dict.fromkeys(trace)) == ["makerspaces_makerspace", "payments_payment"]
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
