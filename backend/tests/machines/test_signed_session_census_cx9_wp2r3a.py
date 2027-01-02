"""Signed adapter starts are admissions, unlike already-performed job facts."""
import pytest
from django.core.cache import cache
from django.urls import resolve

from apps.audit.models import AuditLog
from apps.devices.models import AdapterAccessLog, AdapterBinding
from apps.devices.report_replay import binding_generation
from apps.machines.models import MachineSession, MachineUsageEntry
from apps.managed_hosting.extra_quota_counters import COUNTERS
from apps.payments.models import Payment
from tests.bookings.census_support_cx9_wp2r3a import routes_reaching
from tests.machines.session_helpers import check_in
from tests.machines.test_session_census_cx9_wp2r3a import START
from tests.modules.switch_matrix_helpers import fill
from tests.modules.switch_matrix_object_helpers import response_pair
from tests.parity_0120.adapter_api.adapter_case import BASE, adapter_case
from tests.parity_0120.adapter_api.test_access_and_locate import _credential
from tests.rbac_f6_helpers import community_member

pytestmark = [pytest.mark.django_db, pytest.mark.area_machines]


def snapshot():
    return [list(model.objects.order_by("pk").values()) for model in
        (MachineSession, MachineUsageEntry, Payment, AuditLog, AdapterAccessLog)]


def test_every_signed_start_obeys_zero_last_replay_next_and_exact_audits(settings):
    settings.MANAGED_PLANS_ENABLED = False
    case = adapter_case("r3-signed-session", caps=("status", "access.authorize", "session.start", "session.stop"))
    space, machine = case["space"], case["machine"]
    space.enabled_features = sorted(set(space.enabled_features) | {"machines.sessions"})
    space.resource_limit_overrides = {"machine_sessions_monthly": 0}
    space.save(update_fields=["enabled_features", "resource_limit_overrides"])
    membership = community_member(space, "r3-signed-member")
    member = membership.user
    check_in(space, membership)
    machine.open_to_all_members = True
    machine.save(update_fields=["open_to_all_members"])
    assert response_pair(_credential(case, member)) == (201, None)
    body = {"binding_id": case["binding_id"], "credential": {"type": "nfc", "value": "04A1B2C3D4"}}
    discovered = [(template, method) for template, method in routes_reaching(START)
        if resolve(fill(template, space)).url_name == "device-adapter-session-start"]
    assert discovered, "Signed start must not disappear from the admission census"
    for template, method in discovered:
        assert method == "POST"
        path = fill(template, space)
        assert path.startswith(BASE)
        relative = path.removeprefix(BASE)
        before = snapshot()
        result = case["sim"].post(relative, body)
        assert response_pair(result) == (409, "machine_sessions_monthly_quota_reached"), result.data
        assert snapshot() == before
        space.resource_limit_overrides = {"machine_sessions_monthly": 1}
        space.save(update_fields=["resource_limit_overrides"])
        cache.clear()
        audit_ids = set(AuditLog.objects.values_list("pk", flat=True))
        result = case["sim"].post(relative, body)
        assert response_pair(result) == (200, None), result.data
        assert (result.data["allowed"], result.data["decision"], result.data["reason"]) == (True, "allowed", "ok")
        row = MachineSession.objects.get(pk=result.data["session_id"])
        binding = AdapterBinding.objects.get(pk=case["binding_id"], device=case["device"], machine=machine)
        assert (row.source, row.machine_id, row.member_id, row.device_job_ref) == (
            "device", machine.pk, member.pk, binding_generation(binding, case["device"].key_version))
        assert COUNTERS["machine_sessions_monthly"](space) == 1
        assert list(AuditLog.objects.exclude(pk__in=audit_ids).order_by("pk").values_list("action", flat=True)) == [
            "machine_session.started", "devices.adapter_access_decided"]
        sessions = list(MachineSession.objects.values())
        replay = case["sim"].post(relative, body)
        assert response_pair(replay) == (200, None), replay.data
        assert replay.data == {"allowed": False, "decision": "denied", "reason": "session_already_live"}
        assert list(MachineSession.objects.values()) == sessions
        assert list(AdapterAccessLog.objects.filter(device=case["device"]).order_by("created_at", "pk")
            .values_list("allowed", "reason", "session_id_snapshot")) == [
                (True, "ok", row.pk), (False, "session_already_live", None)]
        stopped = case["sim"].post(f"sessions/{row.pk}/stop", {"reason": "member"})
        assert response_pair(stopped) == (200, None), stopped.data
        before = snapshot()
        refused = case["sim"].post(relative, body)
        assert response_pair(refused) == (409, "machine_sessions_monthly_quota_reached"), refused.data
        assert snapshot() == before
        assert MachineUsageEntry.objects.filter(machine=machine, source="session").count() == 1
        assert Payment.objects.filter(subject_type="machine_session", subject_id=row.pk).count() == 0
