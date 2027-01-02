"""REVIEW-984: operational notices are suppressed on a repeat of the same condition (dedup key too coarse)."""
import pytest

from apps.integrations.models_contract import NotificationEnvelope
from apps.machines import low_stock
from apps.machines.models import MachineConsumablePool
from apps.maintenance import work_orders
from apps.maintenance.models import WorkOrder
from tests.comp1.world import world
from tests.fixed_roles.helpers import staff_account

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_notifications]


def _rows(space, event, user):
    return NotificationEnvelope.objects.filter(makerspace=space, event=event, recipient=user)


def test_a_work_order_reassigned_back_to_a_previous_assignee_notifies_them_again():
    space, _kind, machine, sm, _member = world("r984-wo")
    tech = staff_account(space, "r984-wo-tech", "technician")
    order = WorkOrder.objects.create(makerspace=space, subject_type="machine", machine=machine, title="Swap tube")
    work_orders.assign(sm, order, tech)
    work_orders.assign(sm, order, sm)
    work_orders.assign(sm, order, tech)  # the technician is handed the order a SECOND time
    assert _rows(space, "work_order_assigned", tech).count() == 2


def test_a_consumable_pool_that_runs_low_again_after_a_refill_alerts_staff_again():
    space, _kind, machine, sm, _member = world("r984-pool")
    pool = MachineConsumablePool.objects.create(
        makerspace=space, machine=machine, material="PLA", initial_grams=1000, remaining_grams=100,
        low_threshold_grams=200)
    assert _rows(space, "consumable_low", sm).count() == 1
    pool.remaining_grams = 900  # new spool loaded
    pool.save(update_fields=["remaining_grams"])
    pool.remaining_grams = 100  # and it runs low again
    pool.save(update_fields=["remaining_grams"])
    assert _rows(space, "consumable_low", sm).count() == 2
