"""Check production transaction boundaries inside pytest-django's rollback wrapper."""

import pytest
from django.db import connection, connections, transaction

from apps.accounts.models import User
from tests.lock_order_tracker import LockOrderTracker, observe_test_connections, track_lock_order
from tests.return_helpers import make_space

pytestmark = pytest.mark.django_db


@pytest.fixture
def observed_locks(db):
    assert connection.atomic_blocks[-1]._from_testcase
    tracker = LockOrderTracker(emulate_test_transactions=True)
    with observe_test_connections(tracker):
        yield tracker


def _user_lock(user):
    assert User.objects.select_for_update().get(pk=user.pk).pk == user.pk


def _tenant_lock(space):
    with connection.cursor() as cursor:
        cursor.execute("SELECT id FROM makerspaces_makerspace WHERE id = %s FOR KEY SHARE", [space.pk])
        assert cursor.fetchone() == (space.pk,)


@pytest.fixture
def fixture_with_lock(observed_locks):
    space = make_space("lock-fixture-separate")
    user = User.objects.create_user(username="lock-fixture-separate")
    with transaction.atomic():
        _user_lock(user)
    return space


def test_fixture_transaction_does_not_share_locks_with_request(observed_locks, fixture_with_lock):
    with transaction.atomic():
        _tenant_lock(fixture_with_lock)
    assert observed_locks.errors == []


@pytest.mark.allow_lock_inversion(reason="Verify that the observer retains locks within one application transaction.")
@pytest.mark.parametrize("nested_savepoint", [False, True])
def test_report_inversion_within_application_transaction(observed_locks, nested_savepoint):
    space = make_space("lock-application-inversion")
    user = User.objects.create_user(username="lock-application-inversion")
    with transaction.atomic():
        if nested_savepoint:
            with transaction.atomic():
                _user_lock(user)
        else:
            _user_lock(user)
        _tenant_lock(space)
    assert observed_locks.errors == [
        "default: level 2 makerspaces_makerspace after level 4 accounts_user"
        " (recent acquisitions: [(4, 'accounts_user')])",
    ]


def test_base_depth_statements_are_autocommit(observed_locks):
    space = make_space("lock-application-autocommit")
    user = User.objects.create_user(username="lock-application-autocommit")
    _user_lock(user)
    _tenant_lock(space)
    assert observed_locks.errors == []


def test_rolled_back_application_transaction_releases_locks(observed_locks):
    space = make_space("lock-application-rollback")
    user = User.objects.create_user(username="lock-application-rollback")
    with pytest.raises(ValueError, match="abort request"), transaction.atomic():
        _user_lock(user)
        raise ValueError("abort request")
    with transaction.atomic():
        _tenant_lock(space)
    assert observed_locks.errors == []


def test_captured_on_commit_callback_starts_fresh(observed_locks, django_capture_on_commit_callbacks):
    space = make_space("lock-application-callback")
    user = User.objects.create_user(username="lock-application-callback")
    executed = []

    def callback():
        with transaction.atomic():
            _tenant_lock(space)
        executed.append(space.pk)

    with django_capture_on_commit_callbacks(execute=True) as callbacks:
        with transaction.atomic():
            _user_lock(user)
            transaction.on_commit(callback)
        assert executed == []
    assert callbacks == [callback]
    assert executed == [space.pk]
    assert observed_locks.errors == []


def test_focused_observer_restores_outer_connection_hooks(observed_locks):
    db = connections["default"]
    hooks = ("_commit", "_rollback", "_set_autocommit")
    outer = tuple(getattr(db, hook) for hook in hooks)
    with track_lock_order():
        for hook, original in zip(hooks, outer):
            assert getattr(db, hook) is not original
    for hook, original in zip(hooks, outer):
        assert getattr(db, hook) is original
