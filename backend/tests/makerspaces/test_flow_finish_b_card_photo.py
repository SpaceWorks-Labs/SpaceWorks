"""MEMBER-FINISH-B (1221): copying a profile photo onto a member card, who may and who may not, with exact refusals.

`test_join_d_card_photo.py` asserts the stranger's refusal as `in (403, 404)`. Here anonymous is 401, a signed-in person who
holds no membership in the space gets exactly what the same person gets for an unknown space id (a refusal, never the
card's existence), and nothing is written to the card. The home control is the card holder, whose copy is a 200.
"""
import pytest
from django.urls import reverse
from rest_framework.test import APIClient

from apps.audit.models import AuditLog
from tests.makerspaces.test_join_d_card_photo import copy, give_profile_photo, user, world  # noqa: F401  (world is a fixture)
from tests.return_helpers import authenticated_client

pytestmark = pytest.mark.django_db(transaction=True)


def test_only_the_holder_copies_a_profile_photo_and_a_stranger_is_refused_like_an_unknown_space(world):  # noqa: F811
    makerspace, _boss, holder, card, rows = world
    give_profile_photo(holder, rows)
    url = reverse("member-card-photo-from-profile", args=[makerspace.pk])
    ghost = reverse("member-card-photo-from-profile", args=[10**9])
    assert APIClient().post(url, {"consent": True}, format="json").status_code == 401
    stranger = authenticated_client(user("fb-card-stranger"))
    real = stranger.post(url, {"consent": True}, format="json")
    unknown = stranger.post(ghost, {"consent": True}, format="json")
    assert (real.status_code, unknown.status_code) == (404, 404)
    assert real.data == unknown.data == {"detail": "Not found.", "code": "not_found"}
    card.refresh_from_db()
    assert card.photo_object_key == "" and not AuditLog.objects.filter(action="member_card.photo_updated").exists()
    assert copy(holder, card).status_code == 200
    card.refresh_from_db()
    assert card.photo_object_key.startswith(f"member-cards/{makerspace.pk}/")
