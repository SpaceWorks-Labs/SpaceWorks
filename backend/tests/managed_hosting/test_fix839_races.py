"""FIX-839 (D03 lane B races): source-shape guards. Each fails if the lock / condition is removed."""
import pytest

from tests.fix839_shapes import assert_shape

CASES = [
    ('apps/managed_hosting/plans.py', 'save_plan', ('select_for_update()', 'update_fields=[*fields')),
    ('apps/managed_hosting/online.py', 'start_checkout', ('select_for_update()', 'invoice_not_open', 'transaction.atomic()', '_claim(')),
    ('apps/managed_hosting/limit_thresholds.py', 'sweep_space', ('Makerspace.objects.select_for_update()',)),
]


@pytest.mark.parametrize("path,name,needles", CASES, ids=[c[1] for c in CASES])
def test_lock_or_condition_is_kept(path, name, needles):
    assert_shape(path, name, *needles)
