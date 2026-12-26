"""FIX-839 (D03 lane B races): source-shape guards. Each fails if the lock / condition is removed."""
import pytest

from tests.fix839_shapes import assert_shape

CASES = [
    ('apps/space_controls/schedule_mail.py', 'send_reminder', ('transaction.atomic()', '_locked_pair(state.pk)')),
    ('apps/space_controls/services_schedule.py', '_locked_pair', ('locked_space(', 'select_for_update(')),
]


@pytest.mark.parametrize("path,name,needles", CASES, ids=[c[1] for c in CASES])
def test_lock_or_condition_is_kept(path, name, needles):
    assert_shape(path, name, *needles)
