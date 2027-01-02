"""FIX-839 (D03 lane B races): source-shape guards. Each fails if the lock / condition is removed."""
import pytest

from tests.fix839_shapes import assert_shape

CASES = [
    ('apps/machines/consumable_profile_services.py', 'update', ('select_for_update()', 'update_fields=[*changed')),
    ('apps/machines/views_materials.py', 'MaterialDetailView.perform_update', ('select_for_update()',)),
    ('apps/machines/service_metering.py', 'reserve_for_request', ('transaction.atomic()', 'select_for_update(of=("self",))')),
    ('apps/machines/service_metering.py', 'reconcile_request', ('transaction.atomic()', 'select_for_update(of=("self",))')),
    ('apps/machines/status_tracking.py', 'change_status', ('select_for_update(no_key=True)', 'values_list("status"')),
]


@pytest.mark.parametrize("path,name,needles", CASES, ids=[c[1] for c in CASES])
def test_lock_or_condition_is_kept(path, name, needles):
    assert_shape(path, name, *needles)
