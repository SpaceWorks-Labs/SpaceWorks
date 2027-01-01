"""Ledger settlement locks its tenant before a payment scoped to that tenant."""

from threading import Event, Thread
from types import SimpleNamespace

import pytest
from django.db import OperationalError, close_old_connections, transaction, connection, connections

from apps.core.lock_order import lock_makerspace
from apps.payments import reconciliation
from apps.payments import services_checkout
from apps.payments.models import Payment
from tests.payments.test_admission_settlement import admission_charge
from tests.return_helpers import make_space, settlement_details

pytestmark = pytest.mark.django_db(transaction=True)


def test_checkout_reexport_preserves_scheduled_checkout_patch(monkeypatch):
    calls = []
    payment = SimpleNamespace(pk=123, created_by=None)
    monkeypatch.setattr(transaction, "on_commit", lambda callback, **_more: callback())
    monkeypatch.setattr(
        services_checkout, "create_checkout_url",
        lambda payment_id, **kwargs: calls.append((payment_id, kwargs["actor"])),
    )
    services_checkout.create_checkout(payment)
    assert calls == [(123, None)]


def test_offline_settlement_serializes_on_its_makerspace_only(monkeypatch):
    space, manager, _, payment = admission_charge()
    other_space = make_space("unrelated-settlement-lock")
    payment_locked = Event()
    release_payment = Event()
    results = {}

    def pause_after_payment_lock(_payment):
        payment_locked.set()
        assert release_payment.wait(10)

    monkeypatch.setattr(reconciliation, "resume_admission_after_settlement", pause_after_payment_lock)
    # This test exercises transaction lock ownership; domain activation has its own
    # integration tests and must not acquire a second lock after this worker commits.
    monkeypatch.setattr(
        "apps.makerspaces.membership_admission_payments.resume_after_payment", lambda _id: None,
    )

    def settle():
        close_old_connections()
        try:
            if connection.vendor == "postgresql":
                with connection.cursor() as cursor:
                    cursor.execute("SET lock_timeout = '5s'")
            row = reconciliation.reconcile_payments(
                actor=manager, makerspace_id=space.pk, payment_ids=[payment.pk],
                target_status=Payment.Status.PAID_OFFLINE, settlement=settlement_details(),
            )[0]
            results["status"] = row.status
        except Exception as exc:
            results["error"] = exc
        finally:
            connections.close_all()

    worker = Thread(target=settle, daemon=True)
    worker.start()
    try:
        assert payment_locked.wait(10)
        # Receipt numbering and write admission serialize on this makerspace.
        with pytest.raises(OperationalError) as blocked, transaction.atomic():
            lock_makerspace(space.pk, role="lock_only", nowait=True)
        driver_error = blocked.value.__cause__
        assert (getattr(driver_error, "sqlstate", None) or driver_error.pgcode) == "55P03"
        with transaction.atomic():
            lock_makerspace(other_space.pk, role="lock_only", nowait=True)
    finally:
        release_payment.set()
        worker.join(10)
    assert not worker.is_alive()
    assert "error" not in results
    assert results["status"] == Payment.Status.PAID_OFFLINE
