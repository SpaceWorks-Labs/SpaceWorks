from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from threading import Barrier

import pytest
from django.db import connections

from apps.audit.models import AuditLog
from apps.payments import ledger_api
from apps.payments.models_ledger_entries import LedgerEntry
from tests.return_helpers import make_space


@pytest.mark.django_db(transaction=True)
def test_simultaneous_identical_receipts_return_one_ledger_entry(monkeypatch):
    space = make_space("line-money-ledger-retry")
    both_started = Barrier(2, timeout=10)
    machine_type = ledger_api._machine_type

    def after_source_lookup(value):
        both_started.wait()
        return machine_type(value)

    def record_receipt():
        try:
            return ledger_api.record_receipt(space, "general", None, Decimal("20"), "usd", "cash", "", None,
                                             "event.grant", "42", None).pk
        finally:
            connections.close_all()

    monkeypatch.setattr(ledger_api, "_machine_type", after_source_lookup)
    with ThreadPoolExecutor(max_workers=2) as executor:
        first = executor.submit(record_receipt)
        second = executor.submit(record_receipt)
        assert first.result(timeout=20) == second.result(timeout=20)

    assert LedgerEntry.objects.filter(makerspace=space, source_kind="event.grant", source_id="42").count() == 1
    assert AuditLog.objects.filter(makerspace=space, action="ledger.entry_created").count() == 1
