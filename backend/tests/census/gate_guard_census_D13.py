"""Reject census HTTP dispatch under caller-held source-gate advisory locks."""
from django.db import connections

from apps.tenant_migration.gate_locks import SOURCE_GATE_LOCK_NAMESPACE


def assert_no_gate_locks():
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
            locks = cursor.fetchall()
        assert locks == [], (
            "Census HTTP request holds source-gate advisory locks; commit or exit "
            "the gate transaction before dispatch", connection.alias, locks,
        )
