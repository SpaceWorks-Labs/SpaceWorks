"""money-once: a cash hand-over is booked once per Idempotency-Key. The first test needs no database."""

from decimal import Decimal
from types import SimpleNamespace

import pytest

from apps.payments import cash_handover
from apps.payments.models_ledger_entries import LedgerEntry
from tests.once_helpers import ACTOR, Log, Rows, books_once


def test_a_repeated_hand_over_is_booked_once(monkeypatch):
    from apps.makerspaces.models import Makerspace

    space, collector, locks = Makerspace(pk=1), SimpleNamespace(pk=7), []
    rows = Rows(LedgerEntry, currency="usd")
    monkeypatch.setattr(cash_handover.rbac, "scope_by_action",
                        lambda *args, **kwargs: SimpleNamespace(exists=lambda: True))
    monkeypatch.setattr(cash_handover, "lock_makerspaces", lambda _ids, *, role, serialize: locks.append(serialize))
    monkeypatch.setattr(cash_handover, "LedgerEntry", SimpleNamespace(
        objects=rows, Domain=LedgerEntry.Domain, Method=LedgerEntry.Method))
    monkeypatch.setattr(cash_handover.ledger_api, "record_expense", lambda *args, **kwargs: rows.create())
    monkeypatch.setattr(cash_handover, "audit", Log(monkeypatch))

    def send(key, actor, amount="12"):
        return cash_handover.record_cash_handover.__wrapped__(
            actor=actor, space=space, collector=collector, amount=Decimal(amount), currency="usd", idempotency_key=key)
    books_once(send, lambda: len(rows.made), lambda key: send(key, ACTOR, "13"))
    assert set(locks) == {True}


@pytest.mark.django_db
def test_the_route_books_once():
    from tests.l5_local.helpers import setup
    from tests.return_helpers import authenticated_client

    space, manager, _ = setup("handover-once", "billing.collection_sheet")
    client = authenticated_client(manager)
    url = f"/api/v1/admin/makerspace/{space.pk}/billing/cash-handovers"
    body = {"collector_id": manager.pk, "amount": "12", "currency": "usd"}
    first, again = (client.post(url, body, format="json", HTTP_IDEMPOTENCY_KEY="k1") for _ in range(2))
    assert (first.status_code, again.status_code) == (201, 201) and first.data == again.data, first.data
    assert "Idempotency-Replayed" not in first.headers and again.headers["Idempotency-Replayed"]
    assert LedgerEntry.objects.filter(makerspace=space, source_kind=cash_handover.SOURCE_KIND).count() == 1
