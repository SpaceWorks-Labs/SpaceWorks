"""The automatic lock-order check leaves a migration run alone, and nothing else."""
from unittest.mock import MagicMock

from django.db.migrations.executor import MigrationExecutor

from tests.lock_order_tracker import LockOrderTracker

# A level 3 row after a level 5 row: an inversion in application code.
INVERTED = ('UPDATE "events_eventregistration" SET "version" = 2', 'UPDATE "events_eventseries" SET "title" = 1')


def run(tracker):
    db = MagicMock(vendor="postgresql", atomic_blocks=[])
    db.connection.info.transaction_status = 2  # inside one transaction
    cursor = MagicMock(rowcount=1)
    cursor.name = None
    for sql in INVERTED:
        tracker(lambda *args: None, sql, (), False, {"connection": db, "cursor": MagicMock(cursor=cursor)})


def test_the_statements_of_a_migration_are_not_ordered():
    """A migration runs alone while the site is closed, one transaction for all its steps."""
    tracker = LockOrderTracker()
    executor = MigrationExecutor.__new__(MigrationExecutor)
    executor.connection, executor.progress_callback, executor.recorder = MagicMock(), None, MagicMock()
    executor.loader = MagicMock()
    migration = MagicMock(replaces=None)
    migration.apply.side_effect = lambda state, editor: run(tracker)
    executor.apply_migration(MagicMock(), migration)
    assert migration.apply.called and tracker.errors == []


def test_the_same_statements_anywhere_else_are_still_refused():
    tracker = LockOrderTracker()
    run(tracker)
    assert any("events_eventseries after level 5 events_eventregistration" in error for error in tracker.errors)
