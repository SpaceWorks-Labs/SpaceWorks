"""Bounded session serialization preserves unlimited admission without a usage count."""
import pytest

from apps.audit.models import AuditLog
from apps.machines.models import MachineSession
from apps.managed_hosting import extra_quotas
from tests.machines.member_support_cx11b_g2 import member_world
from tests.machines.test_cross_audit_session_capacity_cx9_wp2 import allowance, start
from tests.modules.switch_matrix_object_helpers import response_pair

pytestmark = [pytest.mark.django_db, pytest.mark.area_machines]


@pytest.mark.parametrize("native", [False, True])
def test_unlimited_session_admission_never_counts_monthly_usage(native, settings, monkeypatch):
    settings.MANAGED_PLANS_ENABLED = False
    w = member_world(native)
    allowance(w, None)

    def unexpected_counter(_space):
        raise AssertionError("An unlimited session budget must not count usage")

    monkeypatch.setitem(extra_quotas.COUNTERS, "machine_sessions_monthly", unexpected_counter)
    response = start(w.client, w.machine)
    assert response_pair(response) == (201, None)
    row = MachineSession.objects.get(pk=response.data["id"])
    assert (row.machine_id, row.member_id, row.source) == (w.machine.pk, w.member.pk, "member_qr")
    assert AuditLog.objects.filter(makerspace=w.space, action="machine_session.started", target_id=str(row.pk)).count() == 1
