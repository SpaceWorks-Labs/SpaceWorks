"""FIX-839 (D03 lane B races): source-shape guards. Each fails if the lock / condition is removed."""
import pytest

from tests.fix839_shapes import assert_shape

CASES = [
    ('apps/makerspaces/member_card_admin_views_l3.py', 'MemberCardSettingsView.put', ('select_for_update()', 'transaction.atomic()')),
    ('apps/makerspaces/public_profile_validation.py', 'apply_publication', ('touched', 'update_fields=[*touched')),
    ('apps/makerspaces/member_card_views.py', 'MemberCardPhotoView.delete', ('photo_object_key=removed_key', '.update(')),
    ('apps/makerspaces/membership_erasure.py', 'anonymise', ('update_fields=["application_answers", "updated_at"]',)),
]


@pytest.mark.parametrize("path,name,needles", CASES, ids=[c[1] for c in CASES])
def test_lock_or_condition_is_kept(path, name, needles):
    assert_shape(path, name, *needles)
