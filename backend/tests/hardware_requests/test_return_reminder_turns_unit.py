"""Overdue loans of a space that refuses the write never end the reminder run for the others (R31 S1). No database."""
from contextlib import contextmanager, nullcontext
from types import SimpleNamespace as Row

import pytest
from django.utils import timezone

from apps.hardware_requests import services_return_reminders as reminders

NOW = timezone.now()
READ_ONLY = 5


class Loans(list):
    """The few queryset calls the sweep makes, over plain rows in due order."""

    def select_related(self, *_names):
        return self

    order_by = select_related

    def filter(self, **rule):
        return Loans(row for row in self if row.pk == rule["pk"])

    def first(self):
        return self[0] if self else None

    def update(self, **_values):
        return len(self)


@pytest.fixture
def run(monkeypatch):
    def sweep(spaces, limit):
        sent, loans = [], Loans(Row(pk=pk, makerspace_id=space, makerspace=None, return_due_at=NOW)
                                for pk, space in enumerate(spaces, 1))

        @contextmanager
        def gate(space_id, *, operation, counts):
            counts["skipped"] += space_id == READ_ONLY
            yield space_id != READ_ONLY

        monkeypatch.setattr(reminders, "_legacy_rows", lambda _now: loans)
        monkeypatch.setattr(reminders, "fanout_tenant_write", gate)
        monkeypatch.setattr(reminders, "transaction", Row(atomic=nullcontext))
        monkeypatch.setattr("apps.core.lock_order.lock_makerspaces", lambda *_a, **_k: None)
        monkeypatch.setattr(reminders.notifications, "notify_return_due", lambda row: sent.append(row.pk) or True)
        monkeypatch.setattr(reminders.audit, "record", lambda *_a, **_k: None)
        monkeypatch.setattr(reminders, "emit_notification", lambda *_a, **_k: None)
        return reminders._run_legacy_return_reminders(now=NOW, limit=limit), sent
    return sweep


def test_loans_of_a_read_only_space_do_not_hold_back_the_others(run):
    assert run([READ_ONLY] * 3 + [6], limit=2) == ({"sent": 1, "skipped": 3}, [4])


def test_the_limit_still_ends_the_run(run):
    assert run([6] * 5, limit=2) == ({"sent": 2, "skipped": 0}, [1, 2])
