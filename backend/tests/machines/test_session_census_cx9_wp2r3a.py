"""Census of live session creators, including staff starts and reported facts."""
from datetime import timedelta

import pytest
from django.urls import resolve
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.machines import sessions_device, sessions_service
from apps.machines.models import MachineSession
from apps.makerspaces.limit_registry import ENFORCEMENT
from apps.managed_hosting.extra_quota_counters import COUNTERS, month_start
from tests.bookings.census_support_cx9_wp2r3a import routes_reaching, writers_of
from tests.machines.member_support_cx11b_g2 import member_world
from tests.machines.test_cross_audit_session_capacity_cx9_wp2 import allowance, state
from tests.machines.test_machine_sessions_auto import device_job
from tests.machines.eta_helpers import running
from tests.modules.switch_matrix_helpers import fill
from tests.modules.switch_matrix_object_helpers import client_for, response_pair
from tests.modules.test_switch_matrix_objects_rest_isolation import rolled_back
from tests.modules.test_switch_matrix_objects_rest_support import no_domain_writes

pytestmark = [pytest.mark.django_db, pytest.mark.area_machines]
START = "apps.machines.sessions_service.start"
BUILDERS = {
    "member-machine-session-start": "member_qr",
    "admin-machine-sessions": "staff",
    "device-adapter-session-start": "device",
}


def operations(w):
    result = []
    for template, method in routes_reaching(START):
        name = resolve(fill(template, w.space)).url_name
        assert name in BUILDERS, (name, "Add an exact creator case")
        result.append((name, template, method))
    assert {name for name, _template, _method in result} == set(BUILDERS)
    return result


def send(w, operation):
    name, template, method = operation
    url = fill(template, w.space).replace("987654", str(w.machine.pk))
    client = w.client if BUILDERS[name] == "member_qr" else w.staff_client
    body = {} if BUILDERS[name] == "member_qr" else {"machine_id": w.machine.pk, "member_id": w.member.pk}
    return getattr(client, method.lower())(url, body, format="json")


def test_session_writer_census_distinguishes_admission_from_reported_facts():
    assert writers_of("MachineSession") == {"apps.machines.sessions_service._start_attempt", "apps.machines.sessions_device._open",
        "apps.operations.management.commands._showcase_l23._open"}
    assert ENFORCEMENT["machine_sessions_monthly"] == ("machines/sessions_service.py", "machine_sessions_monthly")
    assert "machine_sessions_monthly" in COUNTERS
    # The showcase is a host fixture command, not an end-user admission route.
    assert routes_reaching("apps.operations.management.commands._showcase_l23._open") == ()


@pytest.mark.parametrize("native", [False, True], ids=["web", "native"])
def test_each_person_transport_creator_zero_last_replay_next(native, settings):
    settings.MANAGED_PLANS_ENABLED = False
    w = member_world(native)
    w.staff_client = client_for(w.actor, w.space, native)
    for operation in operations(w):
        name = operation[0]
        if BUILDERS[name] == "device":
            continue  # Actual Ed25519 HTTP proof lives in the signed-session shard.
        with rolled_back():
            allowance(w, 0)
            before = state()
            with no_domain_writes():
                refused = send(w, operation)
            assert response_pair(refused) == (409, "machine_sessions_monthly_quota_reached")
            assert state() == before
            allowance(w, 1)
            result = send(w, operation)
            assert response_pair(result) == (201, None), result.data
            row = MachineSession.objects.get(pk=result.data["id"])
            assert (row.member_id, row.machine_id, row.source) == (w.member.pk, w.machine.pk, BUILDERS[name])
            before = state()
            with no_domain_writes():
                replay = send(w, operation)
            assert response_pair(replay) == (409, "session_already_live")
            assert state() == before
            sessions_service.stop(row, actor=w.member, reason="member", at=row.started_at + timedelta(minutes=1))
            before = state()
            with no_domain_writes():
                refused = send(w, operation)
            assert response_pair(refused) == (409, "machine_sessions_monthly_quota_reached")
            assert state() == before
            assert COUNTERS["machine_sessions_monthly"](w.space) == 1
            assert list(AuditLog.objects.filter(makerspace=w.space, action__startswith="machine_session.")
                .order_by("pk").values_list("action", flat=True)) == ["machine_session.started", "machine_session.stopped"]


@pytest.mark.parametrize("source", MachineSession.Source.values)
@pytest.mark.parametrize("offset", [-1, 0])
def test_month_counter_counts_every_source_at_the_exact_utc_boundary(source, offset, monkeypatch):
    w = member_world(False)
    w.space.timezone = "Pacific/Kiritimati"
    w.space.save(update_fields=["timezone"])
    at = month_start() + timedelta(microseconds=offset)
    with monkeypatch.context() as clock:
        clock.setattr(timezone, "now", lambda: at)
        row = MachineSession.objects.create(makerspace=w.space, machine=w.machine, machine_type=w.kind,
            member=w.member, source=source, started_at=at, ended_at=at, duration_minutes=0, stop_reason="member")
    assert COUNTERS["machine_sessions_monthly"](w.space) == (0 if offset == -1 else 1)
    row.refresh_from_db()
    assert (row.created_at, row.source) == (at, source)


def test_reported_device_fact_counts_above_zero_quota_and_replay_is_inert(settings):
    settings.MANAGED_PLANS_ENABLED = False
    w = member_world(False)
    allowance(w, 0)
    job = running(w, w.machine, 10, started_ago=1, member=w.member)
    before_ids = set(AuditLog.objects.values_list("pk", flat=True))
    row = sessions_device.on_agent_report(device_job(w, job), "started")
    assert row is not None
    assert (row.source, row.member_id, row.billable) == ("device", w.member.pk, False)
    assert COUNTERS["machine_sessions_monthly"](w.space) == 1
    assert list(AuditLog.objects.exclude(pk__in=before_ids).values_list("action", flat=True)) == ["machine_session.started"]
    before = state()
    with no_domain_writes():
        assert sessions_device.on_agent_report(device_job(w, job), "started") is None
    assert state() == before


@pytest.mark.django_db(transaction=True)
def test_distinct_machines_cannot_spend_the_same_monthly_slot(settings):
    # Exercise the original race with the same exact quota refusal.
    from tests.machines.test_cross_audit_session_capacity_cx9_wp2 import (
        test_sessions_on_different_machines_share_the_last_monthly_slot,
    )
    test_sessions_on_different_machines_share_the_last_monthly_slot(False, settings)
