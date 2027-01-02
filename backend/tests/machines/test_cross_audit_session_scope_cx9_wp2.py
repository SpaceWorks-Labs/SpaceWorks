"""CX9 WP2: fixed roles, machine reach, final sessions and DST billing."""
from datetime import datetime, timedelta, timezone as utc
from decimal import Decimal
from zoneinfo import ZoneInfo

import pytest

from apps.audit.models import AuditLog
from apps.machines import sessions_service as service
from apps.machines.models import Machine, MachineSession, MachineSessionAmendment, MachineUsageEntry
from apps.machines.models_membership_scope import MembershipMachineScope
from apps.machines.sessions_rules import SessionRefused
from apps.makerspaces.models import MakerspaceMembership
from apps.payments.models import Payment
from tests.fixed_roles.helpers import staff_account
from tests.machines.eta_helpers import job
from tests.machines.member_support_cx11b_g2 import member_world
from tests.machines.route_support_cx11b_g2 import command, personal
from tests.machines.session_helpers import session_world
from tests.modules.switch_matrix_object_helpers import client_for, response_pair
from tests.modules.test_switch_matrix_objects_rest_support import no_domain_writes

pytestmark = [pytest.mark.django_db, pytest.mark.area_machines, pytest.mark.area_machine_service]
ROLES = ("space_manager", "inventory_manager", "machine_manager", "event_manager", "booking_manager",
         "handover", "technician", "shop_manager", "fundraising", "member")


def snapshot():
    return [list(model.objects.order_by("pk").values()) for model in
            (MachineSession, MachineSessionAmendment, MachineUsageEntry, Payment, AuditLog)]


@pytest.mark.parametrize("native", [False, True], ids=["web", "native"])
@pytest.mark.parametrize("role", ROLES)
def test_job_decision_exact_permission_for_each_fixed_role(native, role):
    w = member_world(native)
    row = job(w, member=w.member)
    actor = staff_account(w.space, "wp2-role-" + role, role,
                          machine_types=(w.kind,) if role == "machine_manager" else ())
    client = personal(actor, w.space, native) if role == "member" else client_for(actor, w.space, native)
    allowed = role in {"space_manager", "machine_manager"}
    before = list(AuditLog.objects.order_by("pk").values())
    response = command(client, "admin-machine-service-request-accept", "post", [row.pk])
    assert response_pair(response) == ((200, None) if allowed else (403, "permission_denied")), response.data
    row.refresh_from_db()
    assert row.status == ("accepted" if allowed else "pending")
    assert AuditLog.objects.filter(action="machine_service.accepted", target_id=str(row.pk)).count() == int(allowed)
    if not allowed:
        assert list(AuditLog.objects.order_by("pk").values()) == before


@pytest.mark.parametrize("native", [False, True], ids=["web", "native"])
@pytest.mark.parametrize("reach,allowed", [("none", False), ("type", True), ("individual", True), ("sibling", False)])
def test_machine_manager_scope_rechecks_exact_machine_without_widening_to_siblings(native, reach, allowed):
    w = member_world(native)
    sibling = Machine.objects.create(makerspace=w.space, machine_type=w.kind, name="Unassigned sibling")
    actor = staff_account(w.space, "wp2-scoped-manager", "machine_manager",
                          machine_types=(w.kind,) if reach == "type" else ())
    if reach in {"individual", "sibling"}:
        MembershipMachineScope.objects.create(
            membership=MakerspaceMembership.staff_tracks.get(user=actor, makerspace=w.space),
            machine=w.machine if reach == "individual" else sibling)
    row = job(w, member=w.member, target=w.machine)
    before = list(AuditLog.objects.order_by("pk").values())
    response = command(client_for(actor, w.space, native), "admin-machine-service-request-accept", "post", [row.pk])
    assert response_pair(response) == ((200, None) if allowed else (404, "not_found")), response.data
    row.refresh_from_db()
    assert row.status == ("accepted" if allowed else "pending")
    assert AuditLog.objects.filter(action="machine_service.accepted", target_id=str(row.pk)).count() == int(allowed)
    if not allowed:
        assert list(AuditLog.objects.order_by("pk").values()) == before


@pytest.mark.parametrize("operation", ["stop", "amend", "confirm"])
def test_final_session_refuses_every_rewrite_without_usage_payment_or_audit_growth(operation):
    w = session_world("wp2-session-final")
    row = service.start(w.machines[0], w.member, actor=w.member, source="member_qr")
    service.stop(row, actor=w.member, reason="member", at=row.started_at + timedelta(minutes=10))
    before = snapshot()
    with pytest.raises(SessionRefused) as error:
        if operation == "stop":
            service.stop(row, actor=w.member, reason="member")
        elif operation == "amend":
            service.amend(row, w.staff, minutes=100, reason="Attempted rewrite")
        else:
            service.confirm(row, w.staff)
    assert (error.value.status_code, str(error.value.detail["code"])) == (
        409, "session_closed" if operation == "stop" else "session_final")
    assert snapshot() == before
    assert Payment.objects.filter(subject_type="machine_session", subject_id=row.pk).count() == 1
    assert MachineUsageEntry.objects.filter(machine=row.machine, source="session").count() == 1
    assert AuditLog.objects.filter(action="machine_session.stopped", target_id=str(row.pk)).count() == 1


@pytest.mark.parametrize("start", [datetime(2026, 3, 8, 6, 30, tzinfo=utc.utc),
                                  datetime(2026, 11, 1, 5, 30, tzinfo=utc.utc)])
def test_session_duration_uses_elapsed_time_across_both_dst_changes(start):
    w = session_world("wp2-session-dst", increment=1, minimum=0)
    w.space.timezone = "America/New_York"
    w.space.save(update_fields=["timezone"])
    row = service.start(w.machines[0], w.member, actor=w.member, source="member_qr", now=start)
    end = start + timedelta(hours=1)
    assert start.astimezone(ZoneInfo(w.space.timezone)).utcoffset() != end.astimezone(ZoneInfo(w.space.timezone)).utcoffset()
    closed = service.stop(row, actor=w.member, reason="member", at=end)
    assert (closed.started_at, closed.ended_at, closed.duration_minutes) == (start, end, 60)
    charge = Payment.objects.get(subject_type="machine_session", subject_id=row.pk)
    assert (charge.amount, charge.currency, charge.provider, charge.status) == (Decimal("120.00"), "usd", "unclaimed", "pending")
    assert MachineUsageEntry.objects.get(machine=row.machine, source="session").duration_minutes == 60


@pytest.mark.parametrize("native", [False, True], ids=["web", "native"])
def test_duplicate_member_start_is_typed_and_attempts_no_domain_write(native):
    w = member_world(native)
    first = command(w.client, "member-machine-session-start", "post", [w.machine.pk])
    assert response_pair(first) == (201, None)
    before = snapshot()
    with no_domain_writes():
        replay = command(w.client, "member-machine-session-start", "post", [w.machine.pk])
    assert response_pair(replay) == (409, "session_already_live")
    assert snapshot() == before
    assert MachineSession.objects.filter(machine=w.machine, ended_at__isnull=True).count() == 1
    assert AuditLog.objects.filter(action="machine_session.started", target_id=str(first.data["id"])).count() == 1


@pytest.mark.parametrize("native", [False, True], ids=["web", "native"])
@pytest.mark.parametrize("role", ROLES)
def test_completed_job_collection_is_exact_for_every_fixed_role(native, role):
    w = member_world(native)
    from apps.machines.models import MachineServiceRequest
    row = MachineServiceRequest.objects.create(makerspace=w.space, queue=w.queue, requester=w.member,
        member=w.member, title="Ready for collection", status="completed")
    actor = staff_account(w.space, "wp2-collect-" + role, role,
                          machine_types=(w.kind,) if role == "machine_manager" else ())
    client = personal(actor, w.space, native) if role == "member" else client_for(actor, w.space, native)
    allowed = role in {"space_manager", "machine_manager", "handover"}
    before = list(AuditLog.objects.order_by("pk").values())
    response = command(client, "admin-machine-service-request-collect", "post", [row.pk], {"collector_name": "صانع 🔧"})
    assert response_pair(response) == ((200, None) if allowed else (403, "permission_denied")), response.data
    row.refresh_from_db()
    assert row.status == ("collected" if allowed else "completed")
    assert AuditLog.objects.filter(action="machine_service.collected", target_id=str(row.pk)).count() == int(allowed)
    if allowed:
        assert (row.collected_by_id, row.collected_by_name) == (actor.pk, "صانع 🔧")
    else:
        assert list(AuditLog.objects.order_by("pk").values()) == before
