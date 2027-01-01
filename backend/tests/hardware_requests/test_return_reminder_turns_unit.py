"""Overdue loans of a space that refuses the write never end the reminder run for the others (R31 S1). No database."""
from contextlib import contextmanager, nullcontext
from types import SimpleNamespace as Row

import pytest
from django.utils import timezone

from apps.hardware_requests import services_return_reminders as reminders
from apps.operations.sweep_isolation import collect

NOW = timezone.now()
READ_ONLY = 5


class Loans(list):
    """The few queryset calls the sweep makes, over plain rows in due order."""

    def select_related(self, *_names):
        return self

    def order_by(self, *_fields):  # as the sweep asks: never tried first, then the longest ago
        return Loans(sorted(self, key=lambda row: (row.retry is not None, row.retry or NOW, row.pk)))

    def filter(self, **rule):
        return Loans(row for row in self if row.pk == rule["pk"])

    def first(self):
        return self[0] if self else None

    def update(self, *, return_reminder_retry_at, **_values):
        for row in self:
            row.retry = return_reminder_retry_at
        return len(self)


@pytest.fixture
def run(monkeypatch):
    def sweep(spaces, limit, raising=(), runs=1):
        sent, asked = [], []
        sweep.asked = asked
        loans = Loans(Row(pk=pk, makerspace_id=space, makerspace=None, return_due_at=NOW, retry=None)
                      for pk, space in enumerate(spaces, 1))

        @contextmanager
        def gate(space_id, *, operation, counts):
            asked.append(space_id)
            counts["skipped"] = counts.get("skipped", 0) + (space_id == READ_ONLY)
            yield space_id != READ_ONLY

        def notify(row, **_more):
            if row.pk in raising:
                raise RuntimeError("the mail template is broken")
            sent.append(row.pk)
            return True

        monkeypatch.setattr(reminders, "_legacy_rows", lambda _now: loans)
        monkeypatch.setattr(reminders, "fanout_tenant_write", gate)
        monkeypatch.setattr(reminders, "transaction", Row(atomic=nullcontext))
        monkeypatch.setattr("apps.core.lock_order.lock_makerspaces", lambda *_a, **_k: None)
        monkeypatch.setattr(reminders.notifications, "notify_return_due", notify)
        monkeypatch.setattr(reminders.audit, "record", lambda *_a, **_k: None)
        monkeypatch.setattr(reminders, "emit_notification", lambda *_a, **_k: None)
        for _run in range(runs):
            counts = reminders._run_legacy_return_reminders(now=NOW, limit=limit)
        return counts, sent
    return sweep


def test_loans_of_a_read_only_space_do_not_hold_back_the_others(run):
    assert run([READ_ONLY] * 3 + [6], limit=2) == ({"sent": 1, "skipped": 3}, [4])


def test_the_limit_still_ends_the_run(run):
    assert run([6] * 5, limit=2) == ({"sent": 2, "skipped": 0}, [1, 2])


def test_a_closed_space_is_asked_once_and_each_of_its_loans_is_counted(run):
    assert run([READ_ONLY] * 300 + [6], limit=2) == ({"sent": 1, "skipped": 300}, [301])
    assert run.asked == [READ_ONLY, 6]


def test_a_shared_fault_ends_the_run_and_the_run_counts_as_failed(run, monkeypatch):
    monkeypatch.setattr(reminders, "FAILED_LOANS", 30, raising=False)
    with collect() as failures:
        assert run([6] * 50, limit=2, raising=range(1, 51)) == ({"sent": 0, "skipped": 0}, [])
    assert failures.count == 30


def test_loans_that_raise_go_behind_the_ones_not_tried_yet(run, monkeypatch):
    monkeypatch.setattr(reminders, "FAILED_LOANS", 2, raising=False)
    assert run([6] * 3, limit=5, raising=(1, 2))[1] == []
    assert run([6] * 3, limit=5, raising=(1, 2), runs=2)[1] == [3]
