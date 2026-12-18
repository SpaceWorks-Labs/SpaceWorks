"""Decision 619/615: a census request must fail fast, not wait on a lock the test's own connection holds.

The request's lock-only psycopg2 connections (source-gate shared_boundary, notification-cutover boundary)
are separate PostgreSQL sessions. If any of them queues behind a lock held by the test's connection, the
test thread waits on that session while the test's transaction sits idle, which is a deadlock only the
server-side idle-in-transaction watchdog ends (it kills the TEST connection and cascades). This watcher runs
on its own connection, cancels such a waiter after ``grace`` seconds and makes the test fail with the lock
chain. It reads pg_locks/pg_stat_activity only; no product admission is patched or bypassed.
"""
import threading
from contextlib import contextmanager

import psycopg2
from django.db import connection

BLOCKED = (
    "SELECT w.pid, pg_blocking_pids(w.pid), left(w.query, 160) FROM pg_stat_activity w "
    "WHERE w.datname = current_database() AND %s = ANY(pg_blocking_pids(w.pid))"
)


@contextmanager
def fail_fast_on_self_blocking(grace=20.0, poll=1.0):
    if connection.vendor != "postgresql":
        yield
        return
    with connection.cursor() as cursor:
        cursor.execute("SELECT pg_backend_pid()")
        own_pid = cursor.fetchone()[0]
    stop, seen, found = threading.Event(), {}, []
    watcher = psycopg2.connect(**connection.get_connection_params())
    watcher.autocommit = True

    def run():
        with watcher.cursor() as cursor:
            while not stop.wait(poll):
                cursor.execute(BLOCKED, [own_pid])
                rows = cursor.fetchall()
                for pid in list(seen):
                    if pid not in {row[0] for row in rows}:
                        del seen[pid]
                for pid, blockers, query in rows:
                    seen[pid] = seen.get(pid, 0.0) + poll
                    if seen[pid] >= grace:
                        found.append((pid, blockers, query))
                        cursor.execute("SELECT pg_cancel_backend(%s)", [pid])
                        seen.pop(pid, None)

    thread = threading.Thread(target=run, daemon=True, name="census-lock-watch")
    thread.start()
    try:
        yield
    finally:
        stop.set()
        thread.join(5)
        watcher.close()
    assert not found, (
        "Census HTTP request queued a separate session behind a lock held by the test's own connection "
        "(module-long transaction); the waiter was cancelled instead of deadlocking the slot", found)
