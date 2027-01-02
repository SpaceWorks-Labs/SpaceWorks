import hashlib
from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from rest_framework.exceptions import NotFound

from apps.events.profile_photos import selection_workflow, views_public


def test_photo_options_read_account_public_visibility_once():
    actor = SimpleNamespace(pk=7)
    profiles = [
        SimpleNamespace(pk=pk, membership_id=pk, updated_at=datetime.now(UTC), avatar_key="",
                        membership=SimpleNamespace(makerspace=SimpleNamespace(name=str(pk))))
        for pk in range(1, 4)
    ]
    with (
        patch.object(selection_workflow, "require_owner_event"),
        patch("apps.makerspaces.account_profile.ensure_legacy_pointers"),
        patch.object(selection_workflow.MemberProfile.objects, "filter") as rows,
        patch.object(selection_workflow.EventMemberPresentation.objects, "filter") as selected,
        patch.object(selection_workflow, "account_is_open_web", return_value=True) as public,
        patch.object(selection_workflow, "source_live", return_value=True),
    ):
        rows.return_value.select_related.return_value.order_by.return_value = profiles
        selected.return_value.first.return_value = None
        result = selection_workflow.options(object(), actor)

    public.assert_called_once_with(actor)
    assert [option["public_eligible"] for option in result["options"]] == [True, True, True]


@pytest.mark.parametrize("change", ["deleted", "different_profile", "avatar_removed"])
def test_prepared_public_photo_requires_the_same_live_profile(change):
    initial = SimpleNamespace(pk=1, membership_id=1, avatar_key="avatar", updated_at=datetime.now(UTC))
    fresh = SimpleNamespace(**vars(initial))
    if change == "different_profile":
        fresh.pk, fresh.membership_id = 2, 2
    elif change == "avatar_removed":
        fresh.avatar_key = ""
    card = SimpleNamespace(public_id="card", presentation=SimpleNamespace(event=SimpleNamespace(makerspace_id=1)),
                           scope="team")
    photo = SimpleNamespace(profile_id=1, membership_id=1, pixels=b"data",
                            source_revision=selection_workflow.source_revision(initial),
                            source_key_digest=hashlib.sha256(b"avatar").hexdigest())

    with (
        patch.object(views_public.EventMemberCard.objects, "select_related") as rows,
        patch("apps.makerspaces.public_profile_access._request_tenant_ids", return_value=[]),
        patch.object(views_public, "public_profile", side_effect=[(initial, None), (fresh, None)]),
        patch.object(views_public, "prepare_photo", return_value=photo),
        pytest.raises(NotFound) as error,
    ):
        rows.return_value.filter.return_value.first.side_effect = [card, None if change == "deleted" else card]
        views_public.PublicCardPhotoView().get(SimpleNamespace(headers={}), "event", "card")

    assert error.value.status_code == 404
    assert error.value.get_codes() == "not_found"
