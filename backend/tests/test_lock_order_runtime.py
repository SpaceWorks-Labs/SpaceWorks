"""Exercise the suite-wide SQL observer against PostgreSQL transactions."""

import pytest
from apps.core.lock_order import lock_makerspace
from django.db import connection, transaction

from apps.accounts.models import User
from tests.lock_order_tracker import LockOrderTracker, observe_test_connections
from tests.return_helpers import make_space

pytestmark = pytest.mark.django_db(transaction=True)


def _key_share(space):
    with connection.cursor() as cursor:
        cursor.execute('SELECT m."id" FROM "makerspaces_makerspace" AS m WHERE m."id" = %s FOR KEY SHARE OF m',
                       [space.pk])
        # The observer must leave results available to the original caller.
        assert cursor.fetchone() == (space.pk,)


@pytest.mark.allow_lock_inversion(reason="This test verifies that a raw KEY SHARE after a user lock is reported.")
def test_raw_key_share_inversion_is_recorded_even_when_the_call_succeeds():
    space = make_space("raw-key-share-order")
    user = User.objects.create_user(username="raw-key-share-order")
    tracker = LockOrderTracker()
    with observe_test_connections(tracker), transaction.atomic():
        User.objects.select_for_update().get(pk=user.pk)
        _key_share(space)
    assert len(tracker.errors) == 1
    assert "level 2 makerspaces_makerspace after level 4 accounts_user" in tracker.errors[0]


@pytest.mark.allow_lock_inversion(reason="This test verifies that upgrading a held tenant lock counts as a new acquisition.")
def test_a_lock_upgrade_counts_as_a_new_acquisition():
    space = make_space("lock-upgrade-order")
    user = User.objects.create_user(username="lock-upgrade-order")
    tracker = LockOrderTracker()
    with observe_test_connections(tracker), transaction.atomic():
        _key_share(space)
        User.objects.select_for_update().get(pk=user.pk)
        _key_share(space)
        with connection.cursor() as cursor:
            cursor.execute('SELECT "id" FROM "makerspaces_makerspace" WHERE "id" = %s FOR SHARE', [space.pk])
    assert len(tracker.errors) == 2
    assert f"makerspaces_makerspace PK {space.pk} lock strength upgrade from KEY SHARE to SHARE" in tracker.errors[0]
    assert "level 2 makerspaces_makerspace after level 4 accounts_user" in tracker.errors[1]


@pytest.mark.allow_lock_inversion(reason="This test deliberately requests a stronger lock without taking any child locks.")
@pytest.mark.parametrize("initial_mode", ["KEY SHARE", "SHARE", "NO KEY UPDATE"])
def test_same_row_strength_upgrade_fails_without_a_level_inversion(initial_mode):
    from tests.lock_order_tracker import track_lock_order

    space = make_space("lock-upgrade-alone")
    with pytest.raises(AssertionError, match=f"lock strength upgrade from {initial_mode} to UPDATE"):
        with track_lock_order(), transaction.atomic(), connection.cursor() as cursor:
            cursor.execute(f"SELECT id FROM makerspaces_makerspace WHERE id = %s FOR {initial_mode}", [space.pk])
            assert cursor.fetchone() == (space.pk,)
            lock_makerspace(space.pk, role="lock_only")


def test_rolled_back_savepoint_and_finished_transaction_release_the_observed_locks():
    space = make_space("lock-savepoint-order")
    user = User.objects.create_user(username="lock-savepoint-order")
    with transaction.atomic():
        with pytest.raises(ValueError, match="undo"), transaction.atomic():
            User.objects.select_for_update().get(pk=user.pk)
            raise ValueError("undo")
        assert lock_makerspace(space.pk, role="lock_only").pk == space.pk
        User.objects.select_for_update().get(pk=user.pk)
        _key_share(space)
    with transaction.atomic():
        assert lock_makerspace(space.pk, role="lock_only").pk == space.pk


@pytest.mark.allow_lock_inversion(reason="This test deliberately inverts locks under manual transaction control.")
def test_manual_transactions_are_tracked_and_reset_after_rollback():
    space = make_space("lock-manual-transaction")
    user = User.objects.create_user(username="lock-manual-transaction")
    tracker = LockOrderTracker()
    connection.set_autocommit(False)
    try:
        with observe_test_connections(tracker):
            User.objects.select_for_update().get(pk=user.pk)
            _key_share(space)
            connection.rollback()
            _key_share(space)
            User.objects.select_for_update().get(pk=user.pk)
    finally:
        connection.rollback()
        connection.set_autocommit(True)
    assert len(tracker.errors) == 1
    assert "level 2 makerspaces_makerspace after level 4 accounts_user" in tracker.errors[0]


@pytest.mark.allow_lock_inversion(reason="Reproduce an inversion after reusing the same Atomic decorator.")
def test_reused_atomic_and_on_commit_start_a_new_physical_transaction():
    space = make_space("lock-reused-atomic")
    user = User.objects.create_user(username="lock-reused-atomic")
    tracker = LockOrderTracker()

    @transaction.atomic
    def command(*, invert=False, callback=None):
        if invert:
            User.objects.select_for_update().get(pk=user.pk)
        _key_share(space)
        if callback:
            transaction.on_commit(callback)

    with observe_test_connections(tracker):
        command(callback=lambda: command(invert=True))
        command(invert=True)
    assert len(tracker.errors) == 2
    assert all("level 2 makerspaces_makerspace after level 4 accounts_user" in error for error in tracker.errors)


@pytest.mark.allow_lock_inversion(reason="Verify that outer manual locks survive a nested Django savepoint.")
def test_manual_outer_lock_is_retained_when_nested_atomic_releases_savepoint():
    space = make_space("lock-nested-manual")
    user = User.objects.create_user(username="lock-nested-manual")
    tracker = LockOrderTracker()
    connection.set_autocommit(False)
    try:
        with observe_test_connections(tracker):
            User.objects.select_for_update().get(pk=user.pk)
            with transaction.atomic():
                _key_share(space)
            connection.commit()
            _key_share(space)
    finally:
        connection.rollback()
        connection.set_autocommit(True)
    assert len(tracker.errors) == 1
    assert "level 2 makerspaces_makerspace after level 4 accounts_user" in tracker.errors[0]


@pytest.mark.allow_lock_inversion(reason="Reacquire a tenant lock released by a SQL savepoint rollback.")
def test_sql_savepoints_release_and_rollback_under_explicit_begin():
    space = make_space("lock-sql-savepoint")
    user = User.objects.create_user(username="lock-sql-savepoint")
    tracker = LockOrderTracker()
    with observe_test_connections(tracker), connection.cursor() as cursor:
        cursor.execute('BEGIN; SAVEPOINT "outer;scope"; SAVEPOINT inner_scope')
        try:
            _key_share(space)
            cursor.execute('RELEASE inner_scope; ROLLBACK WORK TO SAVEPOINT "outer;scope"')
            cursor.execute('SELECT id FROM accounts_user WHERE id = %s FOR UPDATE', [user.pk])
            _key_share(space)
            cursor.execute('COMMIT; BEGIN')
            _key_share(space)
        finally:
            cursor.execute('ROLLBACK')
    assert len(tracker.errors) == 1
    assert "level 2 makerspaces_makerspace after level 4 accounts_user" in tracker.errors[0]


@pytest.mark.allow_lock_inversion(reason="Acquire two makerspaces in descending physical PK order.")
def test_same_table_pk_order_across_statements():
    first, second = (make_space(f"lock-descending-{index}") for index in range(2))
    tracker = LockOrderTracker()
    with observe_test_connections(tracker), transaction.atomic():
        _key_share(second)
        _key_share(first)
    assert tracker.errors == [
        f"default: makerspaces_makerspace acquired PKs ({first.pk},) out of ascending order after {second.pk}",
    ]


@pytest.mark.parametrize("kind", ["envelope", "delivery"])
@pytest.mark.allow_lock_inversion(reason="Acquire two notification rows from the same table in descending PK order.")
def test_notification_pk_order_across_statements(kind):
    from apps.integrations.models_contract import NotificationDelivery, NotificationEnvelope

    space = make_space("lock-notification-order")
    rows = [NotificationEnvelope.objects.create(makerspace=space, source_kind="legacy.lifecycle", audience="staff",
                                                dedup_key=f"runtime-lock-order-{index}") for index in range(2)]
    if kind == "delivery":
        rows = [NotificationDelivery.objects.create(envelope=row, makerspace=space, channel="telegram") for row in rows]
    first, second = rows
    model = type(first)
    tracker = LockOrderTracker()
    with observe_test_connections(tracker), transaction.atomic():
        model.objects.select_for_update().get(pk=second.pk)
        model.objects.select_for_update().get(pk=first.pk)
    assert tracker.errors == [
        f"default: {model._meta.db_table} acquired PKs ({first.pk},) out of ascending order after {second.pk}",
    ]


@pytest.mark.parametrize("write", ["known_pk", "unknown_pk", "delete", "cte"])
@pytest.mark.allow_lock_inversion(reason="Verify that UPDATE and DELETE acquire row locks without FOR UPDATE.")
def test_implicit_writes_are_lock_acquisitions(write):
    space = make_space("lock-implicit-write")
    user = User.objects.create_user(username="lock-implicit-write")
    tracker = LockOrderTracker()
    with observe_test_connections(tracker), transaction.atomic(), connection.cursor() as cursor:
        if write == "known_pk":
            assert User.objects.filter(pk=user.pk).update(is_active=False) == 1
        elif write == "unknown_pk":
            assert User.objects.filter(username=user.username).update(is_active=False) == 1
        elif write == "delete":
            cursor.execute('DELETE FROM accounts_user WHERE id = %s', [user.pk])
            assert cursor.rowcount == 1
        else:
            cursor.execute('WITH changed AS (UPDATE accounts_user SET is_active = false WHERE id = %s RETURNING id) '
                           'SELECT id FROM changed WHERE false', [user.pk])
            assert cursor.rowcount == 0
        _key_share(space)
    assert len(tracker.errors) == 1
    assert "level 2 makerspaces_makerspace after level 4 accounts_user" in tracker.errors[0]


def test_named_cursor_lock_is_rejected_before_fetch_can_reorder_it():
    space = make_space("lock-named-fetch")
    with transaction.atomic(), connection.chunked_cursor() as cursor:
        with pytest.raises(AssertionError, match="Named cursors cannot acquire tracked locks at FETCH time"):
            cursor.execute('SELECT id FROM makerspaces_makerspace WHERE id = %s FOR UPDATE', [space.pk])
