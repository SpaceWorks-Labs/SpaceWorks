"""backend-B24-r3 F4: a database default never replaces the plain Python value of an unsaved row."""
from apps.inventory.models import InventoryProduct
from apps.machines.models import MachineServiceRequest


def test_new_rows_hold_plain_values_before_they_are_saved():
    job, product = MachineServiceRequest(), InventoryProduct()
    assert (job.changes_code, job.pickup_code, job.copies, job.prepay) == ("", "", 1, False)
    assert (product.cost_currency, product.restock_declined) == ("", False)
