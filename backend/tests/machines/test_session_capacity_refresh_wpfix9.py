"""Fresh quota admission serializes cached callers and retries in tenant/machine order."""
from threading import Barrier, Event, Lock
from time import monotonic

import pytest
from tests.support.concurrency import _BoundedThreadPoolExecutor as ThreadPoolExecutor
from django.db import close_old_connections, connection, connections, transaction

from apps.audit.models import AuditLog
from apps.machines import sessions_service
from apps.machines.models import Machine, MachineSession, MachineUsageEntry
from apps.makerspaces.models import Makerspace
from apps.managed_hosting import extra_quotas, space_quotas
from apps.payments.models import Payment
from tests.machines.member_support_cx11b_g2 import member_world
from tests.machines.route_support_cx11b_g2 import personal
from tests.machines.test_cross_audit_session_capacity_cx9_wp2 import allowance, start
from tests.modules.switch_matrix_object_helpers import response_pair

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_machines]
KEY = "machine_sessions_monthly"


def no_usage_or_debt(space):
    assert MachineUsageEntry.objects.filter(machine__makerspace=space).count() == 0
    assert Payment.objects.filter(makerspace=space).count() == 0


@pytest.mark.parametrize("native", [False, True], ids=["browser", "native"])
def test_preloaded_unlimited_machines_share_one_subsequently_bounded_monthly_slot(native, settings, monkeypatch):
    if connection.vendor != "postgresql":
        pytest.skip("Requires PostgreSQL row locks")
    settings.MANAGED_PLANS_ENABLED = False
    w = member_world(native)
    second = Machine.objects.create(makerspace=w.space, machine_type=w.kind, name="Second quota machine",
                                    open_to_all_members=True, is_public=True)
    clients = [w.client, personal(w.member, w.space, native)]
    allowance(w, None)
    preloaded = {row.pk: row for row in Machine.objects.select_related("makerspace", "machine_type").filter(
        pk__in=[w.machine.pk, second.pk])}
    assert [space_quotas.quota_limit(row.makerspace, KEY) for row in preloaded.values()] == [None, None]
    # This commits before either retained instance is passed to the real start service.
    allowance(w, 1)
    real_start, counter = sessions_service.start, extra_quotas.COUNTERS[KEY]
    barrier, first_count, two_counts, release = Barrier(2), Event(), Event(), Event()
    mutex, pids, counting_pids, counts = Lock(), [], [], []

    def retained_start(machine, *args, **kwargs):
        return real_start(preloaded[machine.pk], *args, **kwargs)

    def held_count(space):
        used = counter(space)
        with connection.cursor() as cursor:
            cursor.execute("SELECT pg_backend_pid()")
            pid = cursor.fetchone()[0]
        with mutex:
            counts.append(used)
            counting_pids.append(pid)
            first_count.set()
            if len(counts) == 2:
                two_counts.set()
        # Hold the actual counted value until the peer either waits on the tenant
        # lock or also counts. An unlocked implementation deterministically spends 0 twice.
        assert release.wait(timeout=20)
        return used

    monkeypatch.setattr(sessions_service, "start", retained_start)
    monkeypatch.setitem(extra_quotas.COUNTERS, KEY, held_count)

    def worker(index, machine):
        close_old_connections()
        try:
            with connection.cursor() as cursor:
                cursor.execute("SET lock_timeout = '12s'")
                cursor.execute("SELECT pg_backend_pid()")
                with mutex:
                    pids.append(cursor.fetchone()[0])
            barrier.wait(timeout=10)
            return response_pair(start(clients[index], machine))
        finally:
            connections.close_all()

    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(worker, index, machine) for index, machine in enumerate([w.machine, second])]
        try:
            assert first_count.wait(timeout=10)
            observed_peer = False
            deadline = monotonic() + 8
            while monotonic() < deadline:
                if two_counts.is_set():
                    observed_peer = True
                    break
                with connection.cursor() as cursor:
                    cursor.execute("SELECT EXISTS (SELECT 1 FROM unnest(%s::int[]) AS worker(pid) "
                                   "WHERE %s = ANY(pg_blocking_pids(worker.pid)))", [pids, counting_pids[0]])
                    if cursor.fetchone()[0]:
                        observed_peer = True
                        break
                two_counts.wait(timeout=0.02)
            assert observed_peer is True
        finally:
            release.set()
        results = [future.result(timeout=20) for future in futures]

    assert sorted(results) == [(201, None), (409, "machine_sessions_monthly_quota_reached")]
    assert counts == [0, 1]
    assert MachineSession.objects.filter(makerspace=w.space).count() == 1
    row = MachineSession.objects.get(makerspace=w.space)
    assert row.machine_id in preloaded
    assert (row.member_id, row.source) == (w.member.pk, "member_qr")
    assert AuditLog.objects.filter(makerspace=w.space, action="machine_session.started", target_id=str(row.pk)).count() == 1
    assert AuditLog.objects.filter(makerspace=w.space, action="machine_session.started").count() == 1
    no_usage_or_debt(w.space)


def test_limit_appearing_after_fresh_read_releases_machine_before_tenant_retry(settings, monkeypatch):
    if connection.vendor != "postgresql":
        pytest.skip("Requires PostgreSQL row locks")
    settings.MANAGED_PLANS_ENABLED = False
    w = member_world(False)
    allowance(w, None)
    machine = Machine.objects.select_related("makerspace", "machine_type").get(pk=w.machine.pk)
    quota_limit = space_quotas.quota_limit
    changed, locks = Event(), []

    def commit_limit():
        close_old_connections()
        try:
            assert Makerspace.objects.filter(pk=w.space.pk).update(resource_limit_overrides={KEY: 1}) == 1
        finally:
            connections.close_all()

    def limit_after_read(space, key):
        value = quota_limit(space, key)
        if key == KEY and not changed.is_set():
            assert value is None
            with ThreadPoolExecutor(max_workers=1) as pool:
                pool.submit(commit_limit).result(timeout=10)
            changed.set()
        return value

    def trace(execute, sql, params, many, context):
        if "FOR NO KEY UPDATE" in sql:
            if 'FROM "machines_machine"' in sql:
                locks.append("machine")
            elif 'FROM "makerspaces_makerspace"' in sql:
                locks.append("tenant")
        if sql.startswith("ROLLBACK"):
            locks.append("rollback")
        return execute(sql, params, many, context)

    monkeypatch.setattr(space_quotas, "quota_limit", limit_after_read)
    # The real member route also wraps start in an outer transaction. A retry
    # must roll back its savepoint and release the machine lock inside that route.
    with transaction.atomic(), connection.execute_wrapper(trace):
        row = sessions_service.start(machine, w.member, actor=w.member, source="member_qr")
    assert changed.is_set() is True
    assert locks == ["machine", "rollback", "tenant", "machine"]
    assert row.machine_id == w.machine.pk
    assert MachineSession.objects.filter(makerspace=w.space).count() == 1
    assert AuditLog.objects.filter(makerspace=w.space, action="machine_session.started", target_id=str(row.pk)).count() == 1
    no_usage_or_debt(w.space)


def test_truly_unlimited_admission_neither_locks_tenant_capacity_nor_counts_usage(settings, monkeypatch):
    settings.MANAGED_PLANS_ENABLED = False
    w = member_world(False)
    allowance(w, None)
    tenant_locks = []

    def unexpected_counter(_space):
        raise AssertionError("Unlimited admission must not count monthly usage")

    def trace(execute, sql, params, many, context):
        if 'FROM "makerspaces_makerspace"' in sql and "FOR " in sql:
            tenant_locks.append(sql)
        return execute(sql, params, many, context)

    monkeypatch.setitem(extra_quotas.COUNTERS, KEY, unexpected_counter)
    with connection.execute_wrapper(trace):
        response = start(w.client, w.machine)
    assert response_pair(response) == (201, None)
    assert len(tenant_locks) == 1
    assert tenant_locks[0].endswith("FOR KEY SHARE")
    assert MachineSession.objects.filter(makerspace=w.space).count() == 1
    assert AuditLog.objects.filter(makerspace=w.space, action="machine_session.started").count() == 1
    no_usage_or_debt(w.space)
