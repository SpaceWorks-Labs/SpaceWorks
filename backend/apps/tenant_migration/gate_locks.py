from contextlib import contextmanager
from contextvars import ContextVar

import psycopg2
from django.db import connection

from apps.tenant_migration.gate_errors import SourceMigrationGateUnavailable


# PostgreSQL advisory locks are keyed by a pair of signed int32 values. These values
# are deliberately outside the PII namespaces (734201/734202); the import fence uses
# the PII operation setting rather than this namespace.
SOURCE_GATE_LOCK_NAMESPACE = 734_310
UNSCOPED_WRITER_LOCK_KEY = 0
_boundaries = ContextVar("source_gate_open_boundaries", default=())


def is_tenant_lock_key(value):
    return isinstance(value, int) and 0 < value <= 2**31 - 1


def acquire_shared(makerspace_id):
    _execute_transaction("pg_advisory_xact_lock_shared", makerspace_id)


def acquire_exclusive(makerspace_id):
    _execute_transaction("pg_advisory_xact_lock", makerspace_id)


def acquire_unscoped_writer_exclusive():
    _execute_transaction("pg_advisory_xact_lock", UNSCOPED_WRITER_LOCK_KEY)


def try_acquire_exclusive(makerspace_id):
    return _try_transaction("pg_try_advisory_xact_lock", makerspace_id)


def try_acquire_shared(makerspace_id):
    """For a sweep: a space whose gate is being moved right now is left for the next run, not waited for."""
    return _try_transaction("pg_try_advisory_xact_lock_shared", makerspace_id)


def _try_transaction(function, makerspace_id):
    if not connection.in_atomic_block:
        raise RuntimeError("Source migration locks require an atomic transaction.")
    with connection.cursor() as cursor:
        cursor.execute(
            f"SELECT {function}(%s, %s)",
            [SOURCE_GATE_LOCK_NAMESPACE, int(makerspace_id)],
        )
        return bool(cursor.fetchone()[0])


def _execute_transaction(function, makerspace_id):
    if not connection.in_atomic_block:
        raise RuntimeError("Source migration locks require an atomic transaction.")
    _execute(function, makerspace_id)


def _execute(function, makerspace_id):
    with connection.cursor() as cursor:
        cursor.execute(
            f"SELECT {function}(%s, %s)",
            [SOURCE_GATE_LOCK_NAMESPACE, int(makerspace_id)],
        )


@contextmanager
def shared_boundary(makerspace_id):
    """Hold one shared-lock reference without transacting on the caller connection."""
    lock = _BoundarySharedLock(makerspace_id)
    try:
        lock.acquire()
        token = _boundaries.set(_boundaries.get() + (lock,))
        try:
            yield lock
        finally:
            _boundaries.reset(token)
    finally:
        lock.release()


def holds_shared(key):
    """Whether this context already holds the shared lock on a boundary connection.

    Ask before taking it again on another connection: that second request queues behind a waiting exclusive
    one, which waits for the first hold, and PostgreSQL sees no cycle.
    """
    return any(lock.acquired and lock.makerspace_id == key for lock in _boundaries.get())


@contextmanager
def held_for_storage(makerspace_id):
    """Keep the space's gate from closing across storage work that runs with no transaction open."""
    if holds_shared(makerspace_id):
        yield
        return
    with shared_boundary(makerspace_id):
        yield


class _BoundarySharedLock:
    """One idempotent reference held by a dedicated lock-only transaction."""

    def __init__(self, makerspace_id):
        self.makerspace_id = int(makerspace_id)
        self.acquired = False
        self.lock_connection = None

    def acquire(self):
        if self.acquired:
            return
        lock_connection = None
        try:
            lock_connection = _new_lock_connection()
            self.lock_connection = lock_connection
            lock_connection.autocommit = False
            with lock_connection.cursor() as cursor:
                cursor.execute(
                    """
                    SELECT pg_advisory_xact_lock_shared(%s, %s),
                           pg_backend_pid()
                    """,
                    [SOURCE_GATE_LOCK_NAMESPACE, self.makerspace_id],
                )
                lock_backend_pid = cursor.fetchone()[1]
                cursor.execute(
                    """
                    SELECT pg_backend_pid(), EXISTS (
                        SELECT 1 FROM pg_locks
                        WHERE locktype = 'advisory'
                          AND pid = pg_backend_pid()
                          AND classid = %s AND objid = %s
                          AND granted
                    )
                    """,
                    [SOURCE_GATE_LOCK_NAMESPACE, self.makerspace_id],
                )
                retained_backend_pid, lock_is_held = cursor.fetchone()
                if retained_backend_pid != lock_backend_pid or not lock_is_held:
                    raise RuntimeError("The shared advisory lock was not retained.")
            self.acquired = True
        except Exception as exc:
            if lock_connection is not None:
                try:
                    lock_connection.close()
                except Exception:
                    pass
            self.lock_connection = None
            raise SourceMigrationGateUnavailable(
                "The source migration write gate is unavailable."
            ) from exc

    def release(self):
        if not self.acquired:
            return
        lock_connection = self.lock_connection
        release_error = None
        try:
            lock_connection.rollback()
        except Exception as exc:
            release_error = exc
        try:
            lock_connection.close()
        except Exception as exc:
            release_error = release_error or exc
        finally:
            self.lock_connection = None
            self.acquired = False
        if release_error is not None:
            raise SourceMigrationGateUnavailable(
                "The source migration write gate could not be released safely."
            ) from release_error


def _new_lock_connection():
    # Bypass Django's connection lifecycle: this transaction exists only to pin
    # one PostgreSQL backend and hold the source-gate advisory lock. Each call
    # must return a distinct connection so nested boundaries remain independent.
    from config.cloud_database import django_database_spec
    return psycopg2.connect(**django_database_spec().kwargs())


@contextmanager
def unscoped_writer_shared_boundary():
    with shared_boundary(UNSCOPED_WRITER_LOCK_KEY):
        yield
