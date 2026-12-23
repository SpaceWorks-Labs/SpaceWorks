"""backend-B18 F4 (decision 2193): a member's material report is a claim; staff confirm or correct it."""
from decimal import Decimal

import pytest

from apps.machines import consumable_usage
from apps.machines.models import MachineConsumableAdjustment, MachineConsumablePool, MachineServiceRequest
from apps.machines.models_consumable_profiles import MachineTypeConsumable, ServiceRequestConsumableUsage as Usage
from tests.machines.eta_helpers import job
from tests.machines.member_support_cx11b_g2 import member_world
from tests.machines.route_support_cx11b_g2 import command
from tests.modules.switch_matrix_object_helpers import client_for

pytestmark = [pytest.mark.django_db, pytest.mark.area_machines, pytest.mark.area_machine_service]


def _world(status="completed"):
    w = member_world(False)
    row = job(w, member=w.member, title="Claim job")
    from apps.machines.service_workflow import accept
    row = accept(row, w.actor, estimated_minutes=5)
    w.pool = MachineConsumablePool.objects.create(makerspace=w.space, machine_type=w.kind, material="Ply",
                                                  initial_grams="100", remaining_grams="100")
    MachineTypeConsumable.objects.create(makerspace=w.space, machine_type=w.kind, key="ply", name="Ply", unit="g",
                                         record_by=["staff", "member"], estimate_by="staff",
                                         consumable_pool=w.pool)
    if status != "accepted":
        # A queryset update of the status is refused: it is workflow-managed.
        row.status = status
        row.save(update_fields=["status"])
    return w, MachineServiceRequest.objects.get(pk=row.pk)


def _report(w, row, quantity):
    return command(w.client, "member-machine-job-consumables", "post", [row.pk],
                   [{"key": "ply", "quantity": quantity}])


def _remaining(w):
    w.pool.refresh_from_db()
    return w.pool.remaining_grams


def test_a_member_report_draws_nothing_and_staff_record_the_real_figure_once():
    w, row = _world()
    assert _report(w, row, "40").status_code == 200
    assert _remaining(w) == Decimal("100")
    assert [u.phase for u in Usage.objects.filter(service_request=row)] == ["claim"]
    assert _report(w, row, "30").status_code == 200  # a correction replaces the claim
    assert [str(u.quantity) for u in consumable_usage.pending_claims(row)] == ["30.000"]
    saved = command(client_for(w.actor, w.space, False), "admin-machine-job-consumables", "post",
                    [w.space.pk, row.pk], {"phase": "actual", "entries": [{"key": "ply", "quantity": "25"}]})
    assert saved.status_code == 200, saved.data
    assert _remaining(w) == Decimal("75")
    assert consumable_usage.pending_claims(row) == []


def test_a_legacy_member_actual_is_confirmed_without_a_second_draw():
    w, row = _world()
    consumable_usage.record_actuals(row, w.member, [{"key": "ply", "quantity": "10"}], source="member")
    assert _remaining(w) == Decimal("90")
    consumable_usage.record_actuals(row, w.actor, [{"key": "ply", "quantity": "10"}], source="staff")
    assert _remaining(w) == Decimal("90")


def test_a_figure_recorded_before_the_run_is_not_drawn_twice():
    from apps.machines import consumable_stock
    w, row = _world("accepted")
    consumable_usage.record_actuals(row, w.actor, [{"key": "ply", "quantity": "10"}], source="staff")
    assert _remaining(w) == Decimal("90")
    consumable_stock.return_before_run(row, w.actor, w.pool)
    consumable_stock.return_before_run(row, w.actor, w.pool)  # idempotent
    assert _remaining(w) == Decimal("100")
    assert MachineConsumableAdjustment.objects.filter(service_request=row).count() == 2


@pytest.mark.parametrize("status", ["pending", "changes_requested", "quoted"])
def test_staff_cannot_record_actuals_before_the_job_is_accepted(status):
    w, row = _world(status)
    response = command(client_for(w.actor, w.space, False), "admin-machine-job-consumables", "post",
                       [w.space.pk, row.pk], {"phase": "actual", "entries": [{"key": "ply", "quantity": "1"}]})
    assert response.status_code == 409 and _remaining(w) == Decimal("100")
