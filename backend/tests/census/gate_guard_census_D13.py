"""Reject census HTTP dispatch under caller-held source-gate advisory locks."""
from django.db import connections

from apps.tenant_migration.gate_locks import SOURCE_GATE_LOCK_NAMESPACE


def request_only(real, in_request, held):
    """``acquire_shared`` of a test that runs in one transaction: nothing outside a request, noted inside one.

    A request may lock a space its boundary does not hold (a second space, a route without a space target).
    In the product that lock ends with the request's commit; here it stays until the test ends.
    """
    def acquire(makerspace_id):
        if in_request():
            real(makerspace_id)
            held.add(int(makerspace_id))
    return acquire


def unexplained(locks, request_held):
    """The held gate locks that no earlier request of this test left behind (shared ones only)."""
    return [(key, mode) for key, mode in locks if not (mode == "ShareLock" and key in request_held)]


def assert_no_gate_locks(request_held=frozenset()):
    # Inspect every open Django connection, including session locks and key 0.
    # No lock is acquired/released here and product admission is never patched.
    for connection in connections.all(initialized_only=True):
        if connection.connection is None or connection.vendor != "postgresql":
            continue
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT objid, mode FROM pg_locks WHERE locktype = 'advisory' "
                "AND pid = pg_backend_pid() AND classid = %s AND objsubid = 2 "
                "AND granted ORDER BY objid, mode",
                [SOURCE_GATE_LOCK_NAMESPACE],
            )
            locks = unexplained(cursor.fetchall(), request_held)
        assert locks == [], (
            "Census HTTP request holds source-gate advisory locks; commit or exit "
            "the gate transaction before dispatch", connection.alias, locks,
        )
