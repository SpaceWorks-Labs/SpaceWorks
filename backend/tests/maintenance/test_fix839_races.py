"""FIX-839 (D03 lane B races): source-shape guards. Each fails if the lock / condition is removed."""
import pytest

from tests.fix839_shapes import assert_shape

CASES = [
    ('apps/maintenance/repairs/services_contacts.py', 'withdraw_consent', ('select_for_update()', 'update_fields=[*touched')),
    ('apps/maintenance/repairs/services_contacts.py', 'create_contact', ('IntegrityError',)),
]


@pytest.mark.parametrize("path,name,needles", CASES, ids=[c[1] for c in CASES])
def test_lock_or_condition_is_kept(path, name, needles):
    assert_shape(path, name, *needles)
