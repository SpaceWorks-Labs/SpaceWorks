"""FIX-839 (D03 lane B races): source-shape guards. Each fails if the lock / condition is removed."""
import pytest

from tests.fix839_shapes import assert_shape

CASES = [
    ('apps/presence/views_anthias.py', 'AnthiasPlayerDetailView.patch', ('select_for_update()',)),
    ('apps/presence/views_now_config.py', 'StaffNowConfigView.put', ('select_for_update()', 'update_fields=[*data')),
    ('apps/presence/anthias_sync.py', '_claim_player_sync', ('pg_try_advisory_xact_lock',)),
    ('apps/presence/anthias_sync.py', 'sync_player', ('_claim_player_sync(player)',)),
]


@pytest.mark.parametrize("path,name,needles", CASES, ids=[c[1] for c in CASES])
def test_lock_or_condition_is_kept(path, name, needles):
    assert_shape(path, name, *needles)
