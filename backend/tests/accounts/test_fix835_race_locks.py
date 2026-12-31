"""FIX-835 (D03 races): the lock / conditional-UPDATE that closes each confirmed interleaving stays in place.

Deterministic source-shape guards: a real two-thread race needs a committed multi-connection DB, so
these pin the exact serialising statement each fix added.
"""
import inspect

from apps.accounts import services_phone
from apps.apiclients.views_oauth_apps import OAuthAppDetailView
from apps.audit import keys
from apps.card_designs import photos


def test_phone_issue_locks_the_user_before_the_cooldown_check():
    src = inspect.getsource(services_phone._issue)
    assert src.index("transaction.atomic()") < src.index("User.objects.select_for_update()") < src.index("last_sent_at__gte")
    assert src.index("User.objects.select_for_update()") < src.index("send_sms(")


def test_oauth_patch_rereads_rows_under_lock_inside_the_atomic_block():
    src = inspect.getsource(OAuthAppDetailView.patch)
    atomic = src.index("transaction.atomic()")
    assert src.index("OAuthAppRegistration.objects.select_for_update()") > atomic
    assert src.index("get_application_model().objects.select_for_update()") > atomic


def test_attestation_cutover_update_is_conditional_on_a_lower_cutover():
    assert "attested_from_id__lt=cutover" in inspect.getsource(keys.advance_attestation_cutover)


def test_card_photo_remove_locks_the_holder_row_before_reading_the_key():
    src = inspect.getsource(photos.remove)
    assert src.index("transaction.atomic()") < src.index("select_for_update()") < src.index("if not card.photo_object_key")
    assert "transaction.on_commit(lambda: delete_quietly(key), robust=True)" in src
