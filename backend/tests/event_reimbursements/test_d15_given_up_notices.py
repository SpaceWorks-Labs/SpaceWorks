"""d15 F5: a deadline step given up after the last retry is told to the reviewers and the claimant, once."""
from contextlib import nullcontext
from types import SimpleNamespace
from unittest.mock import MagicMock, Mock

import pytest

from apps.event_reimbursements import failure_notices, queue_notices, tasks


@pytest.mark.parametrize(("attempts", "told"), [(tasks.MAX_DEADLINE_ATTEMPTS - 1, 1), (1, 0)])
def test_only_the_last_failed_try_tells(monkeypatch, attempts, told):
    claim = object()
    work = SimpleNamespace(pk=4, attempts=attempts, state="pending", kind="claim_due", due_at=None,
                           claim=claim, award=None, save=Mock())
    items = MagicMock()
    seed = SimpleNamespace(event=SimpleNamespace(pk=2, makerspace_id=1))
    items.select_related.return_value.filter.return_value.first.return_value = seed
    items.select_for_update.return_value.filter.return_value.first.return_value = work
    monkeypatch.setattr(tasks.ReimbursementWorkItem, "objects", items)
    for name in ("boundary_tenant_write", "fences"):
        monkeypatch.setattr(tasks, name, lambda *_, **__: nullcontext())
    monkeypatch.setattr(tasks.transaction, "atomic", nullcontext)
    monkeypatch.setattr(tasks, "lock_event_parent",
                        lambda _event: MagicMock(**{"get.return_value": SimpleNamespace(pk=2, makerspace_id=1, makerspace=None)}))
    monkeypatch.setattr(tasks, "require_module_locked", Mock())
    monkeypatch.setattr("apps.audit.services.record", Mock())
    gave_up = Mock()
    monkeypatch.setattr(tasks, "gave_up", gave_up)

    tasks.defer_failed_work(4)

    assert gave_up.call_count == told
    if told:
        gave_up.assert_called_once_with(claim, key="gave-up:work:4")


def test_the_notice_reaches_the_reviewers_and_the_claimant(monkeypatch):
    programme = SimpleNamespace(pk=9)
    found = MagicMock()
    found.select_related.return_value.filter.return_value.first.return_value = programme
    monkeypatch.setattr(failure_notices.ReimbursementProgramme, "objects", found)
    monkeypatch.setattr("apps.event_reimbursements.notices.coordinates", lambda _row: ("claim", object(), 3))
    claimant, reviewers = Mock(), Mock()
    monkeypatch.setattr("apps.event_reimbursements.notices.enqueue_locked", claimant)
    monkeypatch.setattr("apps.event_reimbursements.queue_notices.enqueue_locked", reviewers)
    row = object()

    failure_notices.gave_up.__wrapped__(row, key="gave-up:work:4")

    reviewers.assert_called_once_with(programme, operation_id="gave-up:work:4", kind="deadline_failed")
    claimant.assert_called_once_with(row, "deadline_failed", identity="gave-up:work:4")


def test_the_reviewers_are_told_it_will_not_be_tried_again(monkeypatch):
    monkeypatch.setattr("apps.integrations.notification_catalog_money.render",
                        lambda _envelope, link: {"subject": "s", "text": "t", "link": link})
    envelope = SimpleNamespace(context={"event_id": 2, "kind": "deadline_failed"}, source_id="9")

    text = queue_notices.render(envelope)["text"]

    assert "will not be tried again" in text and "awaiting review" not in text
