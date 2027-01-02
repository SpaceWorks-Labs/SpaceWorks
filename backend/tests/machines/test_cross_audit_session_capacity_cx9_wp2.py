"""Session monthly quota: zero/last/+1, UTC month edge and different machines."""
from concurrent.futures import wait
from datetime import timedelta
from threading import Barrier

import pytest
from tests.support.concurrency import _BoundedThreadPoolExecutor as ThreadPoolExecutor
from django.core.cache import cache
from django.db import close_old_connections, connection, connections
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.machines import sessions_service
from apps.machines.models import Machine, MachineSession, MachineSessionAmendment, MachineUsageEntry
from apps.managed_hosting.extra_quota_counters import month_start
from apps.payments.models import Payment
from tests.machines.member_support_cx11b_g2 import member_world
from tests.machines.route_support_cx11b_g2 import command, personal
from tests.modules.switch_matrix_object_helpers import response_pair
from tests.modules.test_switch_matrix_objects_rest_support import no_domain_writes

pytestmark = [pytest.mark.django_db, pytest.mark.area_machines]
KEY = "machine_sessions_monthly"


def allowance(w, value):
    w.space.resource_limit_overrides = {KEY: value}
    w.space.save(update_fields=["resource_limit_overrides"])
    cache.clear()


def start(client, machine):
    return command(client, "member-machine-session-start", "post", [machine.pk])


def state():
    return [list(model.objects.order_by("pk").values()) for model in
        (MachineSession, MachineSessionAmendment, MachineUsageEntry, Payment, AuditLog)]


@pytest.mark.parametrize("native", [False, True], ids=["web", "native"])
def test_session_zero_then_last_slot_and_next_refusal_preserve_history(native, settings):
    settings.MANAGED_PLANS_ENABLED = False
    w = member_world(native)
    allowance(w, 0)
    before = state()
    with no_domain_writes():
        refused = start(w.client, w.machine)
    assert response_pair(refused) == (409, KEY + "_quota_reached")
    assert state() == before
    allowance(w, 1)
    admitted = start(w.client, w.machine)
    assert response_pair(admitted) == (201, None)
    row = MachineSession.objects.get(pk=admitted.data["id"])
    assert (row.machine_id, row.member_id, row.source) == (w.machine.pk, w.member.pk, "member_qr")
    sessions_service.stop(row, actor=w.member, reason="member")
    before = state()
    with no_domain_writes():
        refused = start(w.client, w.machine)
    assert response_pair(refused) == (409, KEY + "_quota_reached")
    assert state() == before
    assert MachineSession.objects.filter(makerspace=w.space).count() == 1
    assert MachineUsageEntry.objects.filter(machine=w.machine, source="session").count() == 1
    assert AuditLog.objects.filter(makerspace=w.space, action="machine_session.started").count() == 1
    assert AuditLog.objects.filter(makerspace=w.space, action="machine_session.stopped").count() == 1


@pytest.mark.parametrize("native", [False, True], ids=["web", "native"])
@pytest.mark.parametrize("offset", [-1, 0], ids=["prior-month-last-microsecond", "month-start"])
def test_session_monthly_count_uses_created_at_and_utc_inclusive_boundary(native, offset, monkeypatch, settings):
    settings.MANAGED_PLANS_ENABLED = False
    w = member_world(native)
    w.space.timezone = "Pacific/Kiritimati"
    w.space.save(update_fields=["timezone"])
    at = month_start() + timedelta(microseconds=offset)
    # Seed a CLOSED historical row at either side without updating immutable rows.
    with monkeypatch.context() as clock:
        clock.setattr(timezone, "now", lambda: at)
        archived = MachineSession.objects.create(makerspace=w.space, machine=w.machine, machine_type=w.kind,
            member=w.member, source="member_qr", started_at=at - timedelta(minutes=1), ended_at=at,
            duration_minutes=1, stop_reason="member")
    allowance(w, 1)
    before = state()
    result = start(w.client, w.machine)
    assert response_pair(result) == ((201, None) if offset == -1 else (409, KEY + "_quota_reached"))
    archived.refresh_from_db()
    assert (archived.created_at, archived.duration_minutes) == (at, 1)
    if offset == 0:
        assert state() == before
    else:
        assert MachineSession.objects.filter(makerspace=w.space).count() == 2
        assert AuditLog.objects.filter(makerspace=w.space, action="machine_session.started").count() == 1


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("native", [False, True], ids=["web", "native"])
def test_sessions_on_different_machines_share_the_last_monthly_slot(native, settings):
    if connection.vendor != "postgresql":
        pytest.skip("Requires PostgreSQL row locks")
    settings.MANAGED_PLANS_ENABLED = False
    w = member_world(native)
    second = Machine.objects.create(makerspace=w.space, machine_type=w.kind, name="Second machine",
        open_to_all_members=True, is_public=True)
    other_client = personal(w.member, w.space, native)
    allowance(w, 1)
    barrier = Barrier(2)

    def worker(client, machine):
        close_old_connections()
        try:
            with connection.cursor() as cursor:
                cursor.execute("SET lock_timeout = '5s'")
            barrier.wait(timeout=10)
            return response_pair(start(client, machine))
        finally:
            connections.close_all()

    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(worker, client, machine) for client, machine in
            ((w.client, w.machine), (other_client, second))]
        _, pending = wait(futures, timeout=25)
        assert pending == set()
        results = [future.result(timeout=1) for future in futures]
    assert sorted(results) == [(201, None), (409, KEY + "_quota_reached")]
    assert MachineSession.objects.filter(makerspace=w.space).count() == 1
    assert MachineUsageEntry.objects.filter(machine__makerspace=w.space).count() == 0
    assert Payment.objects.filter(makerspace=w.space).count() == 0
    assert AuditLog.objects.filter(makerspace=w.space, action="machine_session.started").count() == 1
