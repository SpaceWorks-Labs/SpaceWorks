"""The reminder sweep wrote into a space without admitting the write (CI part 5)."""
from types import SimpleNamespace

import pytest
from django.utils import timezone

from apps.core import lock_order
from apps.operations import reminder_sweeper
from tests.return_helpers import make_space

pytestmark = pytest.mark.django_db(transaction=True)


@pytest.fixture
def locked(monkeypatch):
    """The spaces whose row was taken for a write."""
    seen, acquire = set(), lock_order._acquire_rows

    def spy(rows, *, writes, **kwargs):
        seen.update(writes)
        return acquire(rows, writes=writes, **kwargs)

    monkeypatch.setattr(lock_order, "_acquire_rows", spy)
    return seen


def test_each_write_of_the_reminder_sweep_is_admitted(locked, monkeypatch):
    space = make_space("reminders-admitted")
    written = []

    def write(name):
        def record(*_args, **_kwargs):
            written.append((name, space.pk in locked))
            locked.clear()
        return record

    subject = SimpleNamespace(subject="s", kind="k", due_at=timezone.now(), offsets=[0])
    source = SimpleNamespace(key="test.source", discover=lambda *_a: [subject], waits_for_quiet_hours=False,
                             hands_over_in_claim=False, normalize_claim=None)
    monkeypatch.setattr(reminder_sweeper, "_source_enabled", lambda *_a: True)
    monkeypatch.setattr(reminder_sweeper, "schedule_reminders", write("schedule"))
    monkeypatch.setattr(reminder_sweeper.handover, "take_over", write("take_over"))
    monkeypatch.setattr(reminder_sweeper, "claim_reminders", lambda **_kw: [SimpleNamespace(pk=1, claim_token="t")])
    monkeypatch.setattr(reminder_sweeper.handover, "deliver", lambda *_a, **_kw: "dispatched")
    monkeypatch.setattr(reminder_sweeper, "complete_reminder", write("complete"))
    counts = {"dispatched": 0, "skipped": 0, "failed": 0}
    reminder_sweeper._run_source(space, source, timezone.now(), None, 5, counts)
    assert written == [("schedule", True), ("take_over", True), ("complete", True)] and not counts["failed"]


def test_claiming_reminders_admits_the_write(locked):
    from apps.operations.reminder_services import claim_reminders

    space = make_space("claim-admitted")
    assert claim_reminders(makerspace=space, source="test.source") == ()
    assert space.pk in locked


def test_giving_a_claim_back_admits_the_write(locked):
    from apps.operations.reminder_services import release_claim

    space = make_space("release-admitted")
    release_claim(makerspace=space, reminder=SimpleNamespace(pk=1, claim_token="00000000-0000-0000-0000-000000000001"),
                  retry_at=timezone.now())
    assert space.pk in locked
