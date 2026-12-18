"""The census lock watcher cancels a session queued behind the test connection and fails the test."""
import threading
import time

import psycopg2
import pytest
from django.db import connection, transaction

from apps.tenant_migration.gate_locks import SOURCE_GATE_LOCK_NAMESPACE
from tests.census.lock_watch_census_D07 import fail_fast_on_self_blocking

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_tenant_migration]


def test_waiter_behind_the_test_connection_is_cancelled_and_reported():
    outcome = []

    def waiter():
        lock = psycopg2.connect(**connection.get_connection_params())
        try:
            with lock.cursor() as cursor:
                cursor.execute("SELECT pg_advisory_xact_lock_shared(%s, %s)", [SOURCE_GATE_LOCK_NAMESPACE, 4242])
            outcome.append("acquired")
        except psycopg2.errors.QueryCanceled:
            outcome.append("cancelled")
        finally:
            lock.close()

    started = time.monotonic()
    with transaction.atomic():
        with connection.cursor() as cursor:
            cursor.execute("SELECT pg_advisory_xact_lock(%s, %s)", [SOURCE_GATE_LOCK_NAMESPACE, 4242])
        thread = threading.Thread(target=waiter)
        with pytest.raises(AssertionError, match="queued a separate session behind a lock"):
            with fail_fast_on_self_blocking(grace=2.0, poll=0.5):
                thread.start()
                thread.join(30)
    assert outcome == ["cancelled"]
    assert time.monotonic() - started < 30


def test_unblocked_request_passes_through_the_watcher():
    with fail_fast_on_self_blocking(grace=2.0, poll=0.5):
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
