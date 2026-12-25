"""FIX-839 (D03 lane B races): source-shape guards. Each fails if the lock / condition is removed."""
import pytest

from tests.fix839_shapes import assert_shape

CASES = [
    ('apps/shop/services_catalogue.py', '_save_variant', ('select_for_update()', 'save(update_fields=touched)')),
    ('apps/shop/services_catalogue.py', 'save_product', ('select_for_update()', 'update_fields=[*touched')),
    # lock_audited_rows selects the variant FOR UPDATE.
    ('apps/shop/reorder.py', 'stock_fell', ('lock_audited_rows(rows, role="write", of=("self",))',)),
    ('apps/core/lock_order.py', 'lock_audited_rows', ('.select_for_update(',)),
]


@pytest.mark.parametrize("path,name,needles", CASES, ids=[c[1] for c in CASES])
def test_lock_or_condition_is_kept(path, name, needles):
    assert_shape(path, name, *needles)
