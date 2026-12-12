"""Decision 613: fail before HTTP dispatch, rather than deadlock the test slot."""
from unittest.mock import Mock

import pytest
from django.db import connection, transaction
from django.test.client import ClientHandler
from rest_framework.test import APIClient

from apps.tenant_migration.gate_locks import SOURCE_GATE_LOCK_NAMESPACE
from tests.census.gate_guard_census_D13 import assert_no_gate_locks

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_tenant_migration]


@pytest.mark.parametrize("key", [0, 123])
@pytest.mark.parametrize("shared", [False, True])
@pytest.mark.parametrize("session", [False, True])
def test_census_request_fails_before_dispatch_while_gate_lock_is_held(key, shared, session, monkeypatch):
    dispatch = Mock(side_effect=AssertionError("HTTP handler must never run under the test's lock"))
    monkeypatch.setattr(ClientHandler, "get_response", dispatch)
    suffix = "_shared" if shared else ""
    acquire = "pg_advisory_lock" if session else "pg_advisory_xact_lock"
    with transaction.atomic():
        with connection.cursor() as cursor:
            cursor.execute(f"SELECT {acquire}{suffix}(%s, %s)", [SOURCE_GATE_LOCK_NAMESPACE, key])
        try:
            with pytest.raises(AssertionError, match="Census HTTP request holds source-gate advisory locks"):
                APIClient().get("/api/v1/census-lock-guard-must-not-dispatch")
            dispatch.assert_not_called()
        finally:
            if session:
                with connection.cursor() as cursor:
                    cursor.execute(f"SELECT pg_advisory_unlock{suffix}(%s, %s)", [SOURCE_GATE_LOCK_NAMESPACE, key])
                    assert cursor.fetchone() == (True,)
    # Both transaction and session references must be gone after their real release.
    assert_no_gate_locks()


def test_unrelated_advisory_namespace_does_not_trip_the_gate_guard():
    with transaction.atomic():
        with connection.cursor() as cursor:
            cursor.execute("SELECT pg_advisory_xact_lock(%s, %s)", [734_201, 123])
        assert_no_gate_locks()
