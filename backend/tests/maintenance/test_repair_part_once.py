"""money-once: a repair part leaves the stock, or joins the To-Buy list, once per Idempotency-Key (no database)."""

from types import SimpleNamespace

import pytest

from apps.maintenance.models import IssueReport, RepairPart
from apps.maintenance.repairs import history, services_work
from tests.once_helpers import ACTOR, Log, Rows, books_once


@pytest.mark.parametrize("kind", ["used", "needed"])
def test_a_repeated_part_is_recorded_once(monkeypatch, kind):
    issue = IssueReport(pk=4, makerspace_id=1, area="inventory", state="in_progress")
    issue._state.fields_cache["makerspace"] = SimpleNamespace(pk=1)
    rows, taken = Rows(RepairPart), []
    monkeypatch.setattr(history, "lock", lambda row: row)
    monkeypatch.setattr("apps.maintenance.models.IssueEvent", SimpleNamespace(objects=SimpleNamespace(create=lambda **_values: None)))
    monkeypatch.setattr("apps.maintenance.models.RepairPart", SimpleNamespace(objects=rows))
    monkeypatch.setattr(history, "audit", Log(monkeypatch))
    monkeypatch.setattr(services_work, "_require_worker", lambda *args: None)
    monkeypatch.setattr(services_work.areas, "require", lambda *args: None)
    monkeypatch.setattr(services_work, "_product", lambda _issue, pk: SimpleNamespace(pk=pk, name="Bulb"))
    monkeypatch.setattr(services_work, "_to_buy", lambda *args: taken.append(1))
    monkeypatch.setattr("apps.inventory.availability.consume_available", lambda *args, **_more: taken.append(1))

    def send(key, actor, quantity=1):
        return services_work.record_part.__wrapped__(actor, issue, kind=kind, quantity=quantity, product_id=5, idempotency_key=key)
    books_once(send, lambda: len(taken), lambda key: send(key, ACTOR, 2))
    # A repair closed meanwhile still gets the first answer; nothing more is taken.
    issue.state = "closed"
    assert send("k1", ACTOR).repeat_of and len(taken) == 3
