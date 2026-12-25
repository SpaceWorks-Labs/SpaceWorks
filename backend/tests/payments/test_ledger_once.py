"""money-once: an entry typed into the ledger is booked once per Idempotency-Key. The first test needs no database."""

from contextlib import nullcontext
from decimal import Decimal
from types import SimpleNamespace

import pytest

from apps.payments import ledger_api
from apps.payments.models_ledger_entries import LedgerEntry
from tests.once_helpers import Log, Rows, books_once


@pytest.mark.parametrize("record", ["record_expense", "record_receipt"])
def test_a_repeated_entry_is_booked_once(monkeypatch, record):
    from apps.makerspaces.models import Makerspace

    space = Makerspace(pk=1)
    rows, locks = Rows(LedgerEntry, machine_type_id=None), []
    monkeypatch.setattr("apps.tenant_migration.gate_runtime.assert_write_allowed", lambda _space: None)
    monkeypatch.setattr(ledger_api, "lock_makerspaces", lambda _ids, *, role, serialize: locks.append(serialize))
    monkeypatch.setattr(ledger_api, "transaction", SimpleNamespace(atomic=nullcontext))
    monkeypatch.setattr(ledger_api, "LedgerEntry", SimpleNamespace(
        objects=rows, Kind=LedgerEntry.Kind, Domain=LedgerEntry.Domain, Account=LedgerEntry.Account, Method=LedgerEntry.Method))
    monkeypatch.setattr(ledger_api, "_record", ledger_api._record.__wrapped__)
    monkeypatch.setattr(ledger_api, "audit", Log(monkeypatch))

    def send(key, actor, amount="10"):
        return getattr(ledger_api, record)(space, "general", None, Decimal(amount), "usd", "cash", "", None, "manual", "",
                                           actor, category="other", description="Tape", entry_date="2026-12-21",
                                           idempotency_key=key)
    from tests.once_helpers import ACTOR

    books_once(send, lambda: len(rows.made), lambda key: send(key, ACTOR, "11"))
    # A keyed send holds the space's exclusive lock, so two sends of one press cannot pass each other.
    assert locks[0] is True and locks[-1] is False


@pytest.mark.django_db
def test_the_route_books_once():
    from tests.l5_local.helpers import setup
    from tests.test_machines import authenticated_client

    space, manager, _ = setup("ledger-once")
    client = authenticated_client(manager)
    url = f"/api/v1/admin/makerspace/{space.pk}/finance/entries"
    body = {"kind": "expense", "domain": "general", "category": "other_expense", "method": "cash", "amount": "10",
            "currency": "usd", "entry_date": "2026-12-21", "description": "Tape"}
    first, again = (client.post(url, body, format="json", HTTP_IDEMPOTENCY_KEY="k1") for _ in range(2))
    assert (first.status_code, again.status_code, again.data["id"]) == (201, 201, first.data["id"]), first.data
    assert "Idempotency-Replayed" not in first.headers and again.headers["Idempotency-Replayed"]
    changed = client.post(url, {**body, "amount": "11"}, format="json", HTTP_IDEMPOTENCY_KEY="k1")
    assert (changed.status_code, changed.data["code"]) == (409, "idempotency_conflict")
    assert LedgerEntry.objects.filter(makerspace=space, source_kind="manual").count() == 1
