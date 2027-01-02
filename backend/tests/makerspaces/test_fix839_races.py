"""FIX-839 (D03 lane B races): source-shape guards. Each fails if the lock / condition is removed."""
import pytest

from tests.fix839_shapes import assert_shape

CASES = [
    ('apps/makerspaces/member_card_admin_views_l3.py', 'MemberCardSettingsView.put', ('select_for_update()', 'transaction.atomic()')),
    ('apps/makerspaces/public_profile_validation.py', 'apply_publication', ('touched', 'update_fields=[*touched')),
    # The space row is locked first and the card is read again under that lock; an upload takes the same lock.
    ('apps/makerspaces/member_card_views.py', 'MemberCardPhotoView.delete', (
        'require_module_locked(self.card(request, makerspace_id).makerspace_id, "membership")\n'
        '        card = self.card(request, makerspace_id)',)),
    ('apps/makerspaces/member_card_storage.py', '_attach_upload', (
        'lock_makerspace(card.makerspace_id, role="write", no_key=True)', 'objects.select_for_update()')),
    ('apps/makerspaces/membership_erasure.py', 'anonymise', ('update_fields=["application_answers", "updated_at"]',)),
]


@pytest.mark.parametrize("path,name,needles", CASES, ids=[c[1] for c in CASES])
def test_lock_or_condition_is_kept(path, name, needles):
    assert_shape(path, name, *needles)
