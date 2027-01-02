"""Giving up a waiting delivery reads its mail answers first; schedule deletion locks in retention's order."""
from contextlib import nullcontext
from types import SimpleNamespace as NS
from unittest.mock import MagicMock

import pytest

from apps.integrations.models_email import EmailLog
from apps.operations import report_delivery_mail as mail
from apps.operations import report_delivery_retention as retention


def _waiting(monkeypatch, statuses):
    delivery = NS(pk=5, status=mail.Status.WAITING, error="", schedule=NS(makerspace_id=1, makerspace=NS(pk=1), pk=2),
                  save=lambda **kwargs: None)
    rows = MagicMock()
    rows.objects.select_for_update.return_value.select_related.return_value.filter.return_value.first.return_value = delivery
    monkeypatch.setattr(mail, "ReportDelivery", rows)
    logs = MagicMock()
    logs.filter.return_value.values_list.return_value = list(statuses)
    monkeypatch.setattr(EmailLog, "objects", logs)
    monkeypatch.setattr(mail, "lock_makerspace_rows", lambda *args, **kwargs: [])
    monkeypatch.setattr(mail, "lock_delivery", lambda pk, space_id: delivery)
    monkeypatch.setattr(mail, "audit", MagicMock())
    return delivery


@pytest.mark.parametrize("statuses,status,error", [
    (("sent", "sent"), "sent", ""),
    (("sent", "failed"), "failed", "email:failed"),
    (("sent", "pending"), "failed", "email:not_sent"),
    ((), "failed", "email:not_sent"),
])
def test_give_up_reads_the_mail_answers_first(monkeypatch, statuses, status, error):
    delivery = _waiting(monkeypatch, statuses)
    mail.give_up(delivery)
    assert (delivery.status, delivery.error) == (status, error)
    assert mail.audit.record.call_count == 1


def test_schedule_deletion_locks_the_delivery_rows_before_it_queues_their_files(monkeypatch):
    calls = []
    schedule = MagicMock(makerspace_id=1, pk=2, report_key="k")
    locked = schedule.deliveries.select_for_update.return_value.order_by
    locked.side_effect = lambda *fields: calls.append("deliveries") or [NS(object_key="a"), NS(object_key="")]
    monkeypatch.setattr(retention, "lock_makerspaces", lambda *args, **kwargs: calls.append("space"))
    monkeypatch.setattr(retention, "get_object_or_404", lambda *args, **kwargs: schedule)
    monkeypatch.setattr(retention, "ReportSchedule", MagicMock())
    monkeypatch.setattr(retention, "queue_report_file",
                        lambda space, key, now: calls.append(f"file:{key}") or (NS(pk=9), True))
    monkeypatch.setattr(retention, "audit", MagicMock())
    monkeypatch.setattr(retention.transaction, "on_commit", lambda *args, **kwargs: None)
    monkeypatch.setattr(retention.transaction.Atomic, "__enter__", lambda self: None)
    monkeypatch.setattr(retention.transaction.Atomic, "__exit__", lambda self, *args: nullcontext().__exit__(*args))
    retention.delete_schedule(None, schedule)
    assert calls == ["space", "deliveries", "file:a"]
