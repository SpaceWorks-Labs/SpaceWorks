"""A lost managed operation guard reads as an unavailable lock; other failures pass through (no database)."""
from contextlib import contextmanager

import pytest

from apps.backup.managed import operation_lock
from apps.backup.operation_lock import OperationLockUnavailable
from config.cloud_database.session import SessionLost


class _Database:
    closed = False

    def cursor(self):
        database = self

        class Cursor:
            def __enter__(self):
                return self

            def __exit__(self, *exc):
                return False

            def execute(self, sql, params=()):
                if database.closed:
                    raise RuntimeError("connection closed")
                self.row = ((7, True) if "pg_backend_pid" in sql else (True,))

            def fetchone(self):
                return self.row

        return Cursor()


@pytest.fixture
def database(monkeypatch):
    found = _Database()

    @contextmanager
    def connect(_spec):
        yield found

    monkeypatch.setattr(operation_lock, "connect_database", connect)
    monkeypatch.setattr(operation_lock, "database_spec", lambda *args, **kwargs: None)
    monkeypatch.setattr("apps.backup.managed.admission.assert_binding", lambda *args, **_more: {})
    monkeypatch.setattr("apps.backup.managed.admission.deployment_id", lambda *args: "id")
    return found


def test_a_lost_guard_is_an_unavailable_lock_and_stops_the_body(database):
    effects = []
    with pytest.raises(OperationLockUnavailable):
        with operation_lock.managed_operation_lock(environ={}) as guard:
            database.closed = True
            guard.assert_valid()
            effects.append("should-not-run")
    assert effects == []


@pytest.mark.parametrize("error", [ValueError("body"), SessionLost("another session")])
def test_a_failure_of_the_body_is_not_hidden_while_the_guard_holds(database, error):
    with pytest.raises(type(error)) as raised:
        with operation_lock.managed_operation_lock(environ={}):
            raise error
    assert raised.value is error
