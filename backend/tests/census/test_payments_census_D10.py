"""Staff reconciliation x all payment choices, including exact receipt/audit deltas."""
from decimal import Decimal

import pytest

from apps.audit.models import AuditLog
from apps.hardware_requests.exceptions import workflow_exception_handler
from apps.payments import reconciliation
from apps.payments.models import ManualSettlement, Payment
from tests.census.discovery_census_D10 import choices
from tests.modules.switch_matrix_object_helpers import response_pair, rolled_back
from tests.census.support_census_D10 import snapshot
from tests.payments.ledger_fixtures_cx11b_g5 import receipt, seed

pytestmark = [pytest.mark.django_db, pytest.mark.area_payments_ledger]
TARGETS = {"paid_offline": "payment.paid_offline", "waived": "payment.waived"}
TERMINAL_NOOP_EXEMPTIONS = {
    "mark_offline": "Compatibility single-row helper returns an already-terminal row unchanged; strict batch service refuses it.",
    "waive": "Compatibility single-row helper returns an already-terminal row unchanged; strict batch service refuses it.",
    "cancel_pending": "Subject cancellation intentionally returns an already-terminal row unchanged.",
}


@pytest.mark.parametrize("target", sorted(TARGETS))
def test_batch_reconciliation_from_every_real_payment_state(target):
    w = seed(False)
    for state in choices(Payment):
        with rolled_back():
            Payment.objects.filter(pk=w.payment.pk).update(status=state)
            w.payment.refresh_from_db()
            before, audits, receipts = snapshot(), AuditLog.objects.count(), ManualSettlement.objects.count()
            settlement = receipt("D10 exact receipt") if target == "paid_offline" else None
            def call():
                return reconciliation.reconcile_payments(actor=w.actor, makerspace_id=w.space.pk,
                    payment_ids=[w.payment.pk], target_status=target, settlement=settlement)
            if state != "pending":
                with pytest.raises(reconciliation.PaymentConflict) as failure:
                    call()
                response = workflow_exception_handler(failure.value, {})
                assert response_pair(response) == (409, "payment_terminal")
                assert response.data["payment_ids"] == [w.payment.pk]
                assert snapshot() == before
                assert AuditLog.objects.count() == audits
                continue
            result = call()
            assert [payment.pk for payment in result] == [w.payment.pk]
            w.payment.refresh_from_db()
            assert w.payment.status == target
            assert list(AuditLog.objects.order_by("pk").values_list("action", flat=True)[audits:]) == [TARGETS[target]]
            assert ManualSettlement.objects.count() == receipts + int(target == "paid_offline")
            if target == "paid_offline":
                saved = ManualSettlement.objects.get(payment=w.payment)
                assert (saved.amount, saved.currency, saved.method, saved.reference, saved.received_at,
                        saved.recorded_by_id) == (w.payment.amount, w.payment.currency, "cash", "D10 exact receipt",
                                                  settlement["received_at"], w.actor.pk)
            after = snapshot()
            with pytest.raises(reconciliation.PaymentConflict) as failure:
                call()
            assert response_pair(workflow_exception_handler(failure.value, {})) == (409, "payment_terminal")
            assert snapshot() == after


@pytest.mark.parametrize("operation", sorted(TERMINAL_NOOP_EXEMPTIONS))
def test_compatibility_terminal_noops_preserve_all_rows(operation):
    w = seed(False, "loans")
    for state in choices(Payment):
        if state == "pending":
            continue  # Real mutations are proved by the strict reconciliation matrix.
        with rolled_back():
            Payment.objects.filter(pk=w.payment.pk).update(status=state)
            w.payment.refresh_from_db()
            before = snapshot()
            if operation == "cancel_pending":
                result = reconciliation.cancel_pending(makerspace=w.space, actor=w.actor,
                    subject_type=w.payment.subject_type, subject_id=w.payment.subject_id)
            elif operation == "mark_offline":
                result = reconciliation.mark_offline(w.payment, w.actor, settlement=receipt())
            else:
                result = reconciliation.waive(w.payment, w.actor)
            assert (result.pk, result.status) == (w.payment.pk, state)
            assert snapshot() == before


@pytest.mark.parametrize("domain", ["loans", "membership"])
def test_subject_cancellation_changes_only_a_pending_charge_once(domain):
    w = seed(False, domain)
    audits, receipts = AuditLog.objects.count(), ManualSettlement.objects.count()
    result = reconciliation.cancel_pending(makerspace=w.space, actor=w.actor,
        subject_type=w.payment.subject_type, subject_id=w.payment.subject_id)
    w.payment.refresh_from_db()
    assert (result.pk, w.payment.status, w.payment.provider, w.payment.amount, w.payment.currency) == (
        w.payment.pk, "canceled", "unclaimed", Decimal("100.00"), "inr")
    assert ManualSettlement.objects.count() == receipts
    assert list(AuditLog.objects.order_by("pk").values_list("action", flat=True)[audits:]) == ["payment.canceled"]
    after = snapshot()
    replay = reconciliation.cancel_pending(makerspace=w.space, actor=w.actor,
        subject_type=w.payment.subject_type, subject_id=w.payment.subject_id)
    if domain == "membership":  # a membership has a row per term; only a pending one is ever picked
        assert replay is None
    else:
        assert (replay.pk, replay.status) == (w.payment.pk, "canceled")
    assert snapshot() == after
