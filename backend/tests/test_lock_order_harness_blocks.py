"""Where the recorder sees one application transaction end and the next begin (no database needed)."""
from types import SimpleNamespace as NS

import pytest

from tests.lock_order_tracker import LockOrderTracker

USER = 'SELECT "accounts_user"."id" FROM "accounts_user" WHERE "accounts_user"."id" = %s FOR UPDATE'
SPACE = 'SELECT "makerspaces_makerspace"."id" FROM "makerspaces_makerspace" WHERE "makerspaces_makerspace"."id" = %s FOR UPDATE'


class Cursor:
    rowcount = 1

    def fetchmany(self, count):
        return [(1,)]

    def scroll(self, value, mode):
        pass


class Db:
    alias = "default"

    def __init__(self, *blocks):
        self.connection = NS(info=NS(transaction_status=2))
        self.atomic_blocks = list(blocks)


HARNESS, APPLICATION = NS(_from_testcase=True), NS(_from_testcase=False)


def _recorder(*installed_under):
    tracker, db = LockOrderTracker(emulate_test_transactions=True), Db(*installed_under)
    tracker.base_depths[db] = len(db.atomic_blocks)  # as install() counts it

    def call(*statements, blocks):
        """One application call: its outer block, its locks, and the release of the block."""
        db.atomic_blocks = list(blocks)
        for sql in ('SAVEPOINT "s"', *statements, 'RELEASE SAVEPOINT "s"'):
            depth = len(blocks) - (sql.startswith(("SAVEPOINT", "RELEASE")))
            db.atomic_blocks = list(blocks)[:depth]
            tracker(lambda *args: None, sql, [1] if "%s" in sql else [], False,
                    {"connection": db, "cursor": NS(cursor=Cursor())})

    return tracker, call


@pytest.mark.parametrize("under", [(), (HARNESS,)], ids=["committing-test", "rolled-back-test"])
def test_two_calls_in_one_harness_block_are_separate_and_one_call_is_not(under):
    tracker, call = _recorder(*under)
    inside = (*under, HARNESS, APPLICATION)
    call(USER, blocks=inside)
    call(SPACE, blocks=inside)
    assert tracker.errors == []
    call(USER, SPACE, blocks=inside)
    assert len(tracker.errors) == 1 and "makerspaces_makerspace after level 4 accounts_user" in tracker.errors[0]


@pytest.mark.parametrize("under", [(), (HARNESS,)], ids=["committing-test", "rolled-back-test"])
def test_a_wrong_order_after_the_harness_block_has_ended_is_still_reported(under):
    tracker, call = _recorder(*under)
    call(USER, blocks=(*under, HARNESS, APPLICATION))
    call(USER, SPACE, blocks=(*under, APPLICATION))
    assert len(tracker.errors) == 1 and "makerspaces_makerspace after level 4 accounts_user" in tracker.errors[0]


def test_two_calls_in_an_ordinary_outer_transaction_still_count_as_one():
    tracker, call = _recorder()
    call(USER, blocks=(APPLICATION, APPLICATION))
    call(SPACE, blocks=(APPLICATION, APPLICATION))
    assert len(tracker.errors) == 1
