from datetime import datetime
from threading import Barrier
from time import monotonic, sleep
from uuid import UUID, uuid4

import pytest
from django.db import close_old_connections, connection, connections
from django.test.utils import CaptureQueriesContext

from apps.audit.models import AuditLog
from apps.encryption import preparation
from apps.encryption.crypto import PiiUnavailable
from apps.events import services_checkin_sync
from apps.events.models import EventCheckInEvent, EventRegistration
from tests.events.checkin_helpers import (
    client_for,
    make_event,
    make_member,
    make_space,
    make_staff,
    register,
)
from tests.events.test_event_checkin_offline import enable_offline, roster_url, sync_url
from tests.support.concurrency import _BoundedThreadPoolExecutor


def make_offline_batch(slug="checkin-space"):
    space = make_space(slug)
    enable_offline(space)
    event = make_event(space)
    staff = make_staff(space)
    registrations = [register(event, make_member(space, name)) for name in ("first", "later", "winner")]
    client = client_for(staff)
    response = client.get(roster_url(event))
    assert (response.status_code, response.json().get("code")) == (200, None)
    roster = response.json()

    def operation(registration, operation_id):
        return {"operation_id": str(operation_id), "checkin_token": str(registration.checkin_token),
                "reported_occurred_at": roster["issued_at"]}

    def sync(operations, *, sender=client):
        return sender.post(sync_url(event), {"lease_token": roster["lease_token"], "operations": operations}, format="json")

    return event, staff, registrations, operation, sync


@pytest.fixture
def offline_batch():
    return make_offline_batch()


@pytest.mark.django_db(transaction=True)
def test_offline_checkin_and_events_purge_lock_makerspace_before_event(offline_batch):
    from apps.accounts.models import User
    from apps.makerspaces.module_install import uninstall_module
    from apps.makerspaces.module_purge import purge_module

    event, _, (registration, _, _), operation, sync = offline_batch
    with CaptureQueriesContext(connection) as captured:
        response = sync([operation(registration, uuid4())])
    # Read now: a later request empties the connection's query log.
    sync_queries = list(captured)
    assert (response.status_code, response.json().get("code")) == (200, None)
    assert response.json()["results"][0]["outcome"] == "applied"

    actor = User.objects.create_superuser(username="checkin-purge-admin")
    space = event.makerspace
    uninstall_module(space, "event_reimbursements")
    uninstall_module(space, "events")
    with CaptureQueriesContext(connection) as captured:
        result = purge_module(space, "events", actor)
    purge_queries = list(captured)
    assert result["events"] == 1
    assert not EventRegistration.objects.filter(pk=registration.pk).exists()
    response = sync([operation(registration, uuid4())])
    assert (response.status_code, response.json().get("code")) == (404, "not_found")

    for captured in (sync_queries, purge_queries):
        tables = [query["sql"].split('FROM "', 1)[1].split('"', 1)[0]
                  for query in captured if 'FROM "' in query["sql"] and
                  any(lock in query["sql"] for lock in ("FOR UPDATE", "FOR NO KEY UPDATE", "FOR KEY SHARE"))]
        assert tables.index("makerspaces_makerspace") < tables.index("events_event")


@pytest.mark.django_db(transaction=True)
def test_concurrent_claim_of_later_operation_cannot_partially_apply_batch(offline_batch, monkeypatch):
    event, staff, (earlier, later, concurrent), operation, sync = offline_batch
    first_id, contested_id = uuid4(), uuid4()

    def claim_contested_operation():
        close_old_connections()
        try:
            return sync([operation(concurrent, contested_id)], sender=client_for(staff))
        finally:
            connections.close_all()

    prepare_tenants = preparation.prepare_tenants
    interleaved = False
    winner = None

    with _BoundedThreadPoolExecutor(max_workers=1) as pool:
        def interleave(*args, **kwargs):
            nonlocal interleaved, winner
            if not interleaved:
                interleaved = True
                # The first replay check has released the event lock. A second
                # request commits the contested ID while the first prepares keys.
                winner = pool.submit(claim_contested_operation).result(timeout=25)
            return prepare_tenants(*args, **kwargs)

        monkeypatch.setattr(preparation, "prepare_tenants", interleave)
        losing = sync([operation(earlier, first_id), operation(later, contested_id)])

    assert winner is not None
    assert (winner.status_code, winner.json().get("code")) == (200, None)
    assert winner.json()["results"][0]["outcome"] == "applied"
    assert (losing.status_code, losing.json()["code"]) == (409, "operation_conflict")
    assert dict(EventRegistration.objects.filter(event=event).values_list("pk", "status")) == {
        earlier.pk: "registered", later.pk: "registered", concurrent.pk: "attended",
    }
    assert list(EventCheckInEvent.objects.filter(event=event).values_list("operation_id", "registration_id")) == [
        (contested_id, concurrent.pk),
    ]
    assert list(AuditLog.objects.filter(makerspace=event.makerspace, action="event.registration_attended")
                .values_list("target_id", flat=True)) == [str(concurrent.pk)]
    assert AuditLog.objects.filter(makerspace=event.makerspace, action="event.checkin_sync_processed").count() == 1


@pytest.mark.django_db
@pytest.mark.parametrize("fail_second", [False, True])
def test_batch_locks_sorted_keys_before_applying_scans_in_request_order(offline_batch, monkeypatch, fail_second):
    event, _, (first, second, _), operation, sync = offline_batch
    lock_key = services_checkin_sync._operation_lock_key
    first_id, second_id = sorted((UUID(int=1), UUID(int=2)), key=lock_key, reverse=True)
    expected_keys = [lock_key(second_id), lock_key(first_id)]
    lock_operation = services_checkin_sync._lock_operation
    mark_attended = services_checkin_sync.mark_attended_with_event
    acquired = []
    attempted = []

    def lock(cursor, key):
        lock_operation(cursor, key)
        acquired.append(key)

    def attend(registration, **kwargs):
        assert acquired == expected_keys
        operation_id = kwargs["operation_id"]
        attempted.append(operation_id)
        if fail_second and operation_id == second_id:
            assert EventCheckInEvent.objects.filter(operation_id=first_id).exists()
            raise PiiUnavailable()
        return mark_attended(registration, **kwargs)

    monkeypatch.setattr(services_checkin_sync, "_lock_operation", lock)
    monkeypatch.setattr(services_checkin_sync, "mark_attended_with_event", attend)
    response = sync([operation(first, first_id), operation(second, second_id)])

    assert attempted == [first_id, second_id]
    if fail_second:
        assert (response.status_code, response.json()["code"]) == (503, "pii_unavailable")
        assert not EventCheckInEvent.objects.filter(event=event).exists()
        assert not EventRegistration.objects.filter(event=event, status="attended").exists()
        assert not AuditLog.objects.filter(makerspace=event.makerspace,
            action__in=["event.registration_attended", "event.checkin_sync_processed"]).exists()
    else:
        assert (response.status_code, response.json().get("code")) == (200, None)
        assert [(row["operation_id"], row["outcome"]) for row in response.json()["results"]] == [
            (str(first_id), "applied"), (str(second_id), "applied"),
        ]


@pytest.mark.django_db(transaction=True)
def test_cross_space_batches_with_reversed_operations_commit_without_deadlock(monkeypatch):
    first_id, second_id = UUID(int=1), UUID(int=2)
    batches = [make_offline_batch(slug) for slug in ("first-checkin-space", "second-checkin-space")]
    orders = [(first_id, second_id), (second_id, first_id)]
    ready = Barrier(2, timeout=10)
    backend_pids = []
    first_holder_pid = None
    lock_operations = services_checkin_sync._lock_operations

    def lock_together(operation_ids):
        nonlocal first_holder_pid
        # Both transactions hold their own event locks when they reach the shared operation locks.
        with connection.cursor() as cursor:
            cursor.execute("SET LOCAL lock_timeout = '10s'")
            cursor.execute("SELECT pg_backend_pid()")
            pid = cursor.fetchone()[0]
            backend_pids.append(pid)
        ready.wait()
        lock_operations(operation_ids)
        if first_holder_pid is not None:
            return
        first_holder_pid = pid
        other_pid, = set(backend_pids) - {pid}
        # Keep the winning transaction open until PostgreSQL confirms real contention.
        deadline = monotonic() + 5
        with connection.cursor() as cursor:
            while monotonic() < deadline:
                cursor.execute("SELECT pg_blocking_pids(%s)", [other_pid])
                if pid in cursor.fetchone()[0]:
                    return
                sleep(0.01)
        pytest.fail("The second batch never waited on the first batch's operation locks.")

    monkeypatch.setattr(services_checkin_sync, "_lock_operations", lock_together)

    def submit(batch, order):
        _, staff, registrations, operation, sync = batch
        operations = [operation(row, op_id) for row, op_id in zip(registrations[:2], order, strict=True)]
        close_old_connections()
        try:
            return sync(operations, sender=client_for(staff))
        finally:
            connections.close_all()

    with _BoundedThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(submit, batch, order) for batch, order in zip(batches, orders, strict=True)]
        responses = [future.result(timeout=25) for future in futures]

    assert len(backend_pids) == len(set(backend_pids)) == 2
    expected_attendance = set()
    expected_statuses = {
        row.pk: EventRegistration.Status.REGISTERED for _, _, rows, _, _ in batches for row in rows
    }
    winners = 0
    for (event, staff, rows, operation, _), order, response in zip(batches, orders, responses, strict=True):
        assert (response.status_code, response.json().get("code")) == (200, None)
        results = response.json()["results"]
        if results[0]["outcome"] == "applied":
            winners += 1
            expected_results = []
            for row, op_id in zip(rows[:2], order, strict=True):
                reported_at = operation(row, op_id)["reported_occurred_at"]
                attended_at = datetime.fromisoformat(reported_at.replace("Z", "+00:00"))
                expected_results.append({"operation_id": str(op_id), "outcome": "applied", "registration_id": row.pk,
                                         "attended_at": attended_at})
                expected_attendance.add((event.makerspace_id, event.pk, row.pk, op_id, staff.pk,
                                         EventCheckInEvent.Source.OFFLINE_SYNC, attended_at))
                expected_statuses[row.pk] = EventRegistration.Status.ATTENDED
            assert [
                {**result, "attended_at": datetime.fromisoformat(result["attended_at"].replace("Z", "+00:00"))}
                for result in results
            ] == expected_results
        else:
            assert results == [{"operation_id": str(op_id), "outcome": "duplicate_operation"} for op_id in order]

    assert winners == 1
    event_ids = [batch[0].pk for batch in batches]
    assert set(EventCheckInEvent.objects.filter(event_id__in=event_ids).values_list(
        "makerspace_id", "event_id", "registration_id", "operation_id", "actor_id", "source", "attended_at",
    )) == expected_attendance
    assert dict(EventRegistration.objects.filter(event_id__in=event_ids).values_list("pk", "status")) == expected_statuses


@pytest.mark.django_db
def test_changed_replay_takes_precedence_over_unavailable_private_keys(offline_batch, monkeypatch):
    event, _, (previous, changed, fresh), operation, sync = offline_batch
    previous_id, fresh_id = uuid4(), uuid4()
    response = sync([operation(previous, previous_id)])
    assert (response.status_code, response.json().get("code")) == (200, None)
    assert response.json()["results"][0]["outcome"] == "applied"

    def unavailable(*args, **kwargs):
        raise PiiUnavailable()

    monkeypatch.setattr(preparation, "prepare_tenants", unavailable)
    response = sync([operation(fresh, fresh_id), operation(changed, previous_id)])
    assert (response.status_code, response.json()["code"]) == (409, "operation_conflict")
    response = sync([operation(fresh, fresh_id)])
    assert (response.status_code, response.json()["code"]) == (503, "pii_unavailable")
    assert list(EventCheckInEvent.objects.filter(event=event).values_list("operation_id", flat=True)) == [previous_id]
    fresh.refresh_from_db()
    assert fresh.status == "registered"
