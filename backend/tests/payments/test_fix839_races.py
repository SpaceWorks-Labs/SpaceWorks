"""FIX-839 (D03 lane B races): source-shape guards. Each fails if the lock / condition is removed."""
import pytest

from tests.fix839_shapes import assert_shape

CASES = [
    ('apps/payments/donations/sponsors.py', 'save_sponsor', ('select_for_update()',)),
    ('apps/payments/donations/sponsors.py', 'save_perk', ('select_for_update()', 'save(update_fields=list(data))')),
    ('apps/payments/views_finance.py', 'EventBudgetView.put', ('require_capability_locked', 'transaction.atomic()', 'tenant_write')),
]


@pytest.mark.parametrize("path,name,needles", CASES, ids=[c[1] for c in CASES])
def test_lock_or_condition_is_kept(path, name, needles):
    assert_shape(path, name, *needles)
