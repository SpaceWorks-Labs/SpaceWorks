"""The recorder knows every row that one locking statement returned, also a long one (no database needed)."""
import pytest

from tests.lock_order_tracker import LockOrderTracker

ENVELOPE, INTENT = "integrations_notificationenvelope", "integrations_documentemailintent"


class Db:
    alias, connection = "default", object()


class Cursor:
    def __init__(self, keys):
        self.rows, self.at, self.rowcount = [(key,) for key in keys], 0, len(keys)

    def fetchmany(self, count):
        rows = self.rows[self.at:self.at + count]
        self.at += len(rows)
        return rows

    def scroll(self, value, mode):
        self.at = value


def _after_a_long_lock(held, *, order=None):
    tracker, db = LockOrderTracker(), Db()

    def run(sql, params=(), keys=()):
        cursor = Cursor(keys)
        tracker._observe(db, sql, list(params), cursor)
        assert cursor.at == 0  # the caller still reads the whole result

    run(f'SELECT "{ENVELOPE}"."id" AS "pk" FROM "{ENVELOPE}" ORDER BY 1 ASC FOR NO KEY UPDATE', keys=order or held)
    run(f'SELECT "{INTENT}"."id" FROM "{INTENT}" WHERE "{INTENT}"."id" = %s FOR UPDATE', [1], [1])
    return tracker, run


def _again(run, key):
    run(f'SELECT "{ENVELOPE}"."id" FROM "{ENVELOPE}" WHERE "{ENVELOPE}"."dedup_key" = %s FOR NO KEY UPDATE', ["k"], [key])


@pytest.mark.parametrize("count", [5, 32, 33, 400])
def test_a_row_of_a_long_result_is_held_and_any_other_row_is_still_reported(count):
    tracker, run = _after_a_long_lock(list(range(1, count + 1)))
    _again(run, count)
    run(f'UPDATE "{ENVELOPE}" SET "processed_at" = %s WHERE "{ENVELOPE}"."id" IN (%s, %s)', ["now", 1, count], [1, count])
    assert tracker.errors == []
    _again(run, count + 1)
    assert len(tracker.errors) == 1 and f"level 5 {ENVELOPE} after level 6 {INTENT}" in tracker.errors[0]


def test_a_stronger_lock_and_a_wrong_order_in_a_long_result_are_reported():
    tracker, run = _after_a_long_lock(list(range(1, 41)))
    run(f'DELETE FROM "{ENVELOPE}" WHERE "{ENVELOPE}"."id" IN (%s)', [40], [40])
    assert "lock strength upgrade from NO KEY UPDATE to UPDATE" in tracker.errors[0]
    tracker, _run = _after_a_long_lock(None, order=[*range(2, 41), 1])
    assert len(tracker.errors) == 1 and "out of ascending order" in tracker.errors[0]
