"""SECURITY-REVIEW-JOIN F-3: a card photo awaiting staff approval is served on the PUBLIC verify page.

`member_card_storage.photo_bytes` withholds a `pending` photo from print/preview, but `card_designs.verification
._photo_url` signs `card.photo_object_key` directly. With `cards.photo_approval` on and the holder's
`verify_show_photo` set, an unreviewed (possibly abusive) face is reachable by anyone holding the verify link.
The pending photo must not appear (test FAILS: a signed URL is returned).
"""
import pytest

from apps.card_designs import tokens, verification
from apps.makerspaces.models import MemberCardSettings
from tests.makerspaces.test_join_d_card_photo import own_upload, switches, world  # noqa: F401 -- fixture + helpers

pytestmark = pytest.mark.django_db(transaction=True)


def test_pending_photo_is_not_on_the_public_verify_result(world, monkeypatch):  # noqa: F811
    makerspace, _boss, holder, card, rows = world
    switches(makerspace, on={"cards.photo_approval"})
    assert own_upload(holder, card, rows).status_code == 200
    card.refresh_from_db()
    assert card.photo_review_state == "pending" and card.photo_object_key
    MemberCardSettings.objects.update_or_create(makerspace=makerspace, defaults={"public_verify": True})
    type(card).objects.filter(pk=card.pk).update(verify_show_photo=True)
    card.refresh_from_db()
    token = tokens.mint("member_card", card)
    monkeypatch.setattr("apps.card_designs.storage.signed_url", lambda key, **kw: f"https://signed.test/{key}")
    result = verification.check(token.token)
    holder_block = result.get("holder") or {}
    assert not holder_block.get("photo_url"), holder_block
