"""FIX-839 (D03 lane B races): source-shape guards. Each fails if the lock / condition is removed."""
import pytest

from tests.fix839_shapes import assert_shape

CASES = [
    ('apps/managed_hosting/plans.py', 'save_plan', ('select_for_update()', 'update_fields=[*fields')),
    # The invoice lock sits in `_claim` (lock_audited_rows selects FOR UPDATE), and the provider is called outside it.
    ('apps/managed_hosting/online.py', 'start_checkout', ('_claim(',)),
    ('apps/managed_hosting/online.py', '_claim', ('transaction.atomic()', 'lock_audited_rows(', 'invoice_not_open')),
    ('apps/core/lock_order.py', 'lock_audited_rows', ('.select_for_update(',)),
    ('apps/managed_hosting/limit_thresholds.py', 'sweep_space', ('lock_makerspace(space.pk, role="write")',)),
    ('apps/core/lock_order.py', 'lock_makerspace_rows', ('spaces.select_for_update(',)),
]


@pytest.mark.parametrize("path,name,needles", CASES, ids=[c[1] for c in CASES])
def test_lock_or_condition_is_kept(path, name, needles):
    assert_shape(path, name, *needles)
