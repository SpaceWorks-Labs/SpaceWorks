"""MEMBER-FINISH-B (1221): member profile timeline, achievements and image, each route addressed by its own URL name.

The GAP-MEMBER3 shards build these URLs from a base-plus-suffix table, which the citation scan cannot follow. The same
contracts are restated here with `reverse()`, for the account-level routes (`member/profile/...`) and the deprecated
per-space aliases (`member/makerspaces/<id>/profile/...`): the row is created and edited by its owner, someone else's row
answers byte-identically to a missing one and is untouched, and once deleted an edit is the exact 404.
"""
import pytest
from django.urls import reverse

from apps.makerspaces.models import AccountProfile, AccountTimelineEntry, ProfileAchievement
from tests.parity_0120.profile_2.conftest import client_for, make_person, make_space
from tests.parity_0120.profile_fix.conftest import platform_host, storage  # noqa: F401  (fixtures)

pytestmark = pytest.mark.django_db
NAMES = {
    "space": {"timeline": "member-profile-timeline", "timeline-detail": "member-profile-timeline-detail",
              "achievements": "member-profile-achievements", "achievement-detail": "member-profile-achievement-detail"},
    "global": {"timeline": "member-global-profile-timeline", "timeline-detail": "member-global-profile-timeline-detail",
               "achievements": "member-global-profile-achievements",
               "achievement-detail": "member-global-profile-achievement-detail"},
}


def _url(scope, space, kind, pk=None):
    kwargs = {} if scope == "global" else {"makerspace_id": space.pk}
    if pk is not None:
        kwargs["pk"] = pk
    return reverse(NAMES[scope][kind], kwargs=kwargs)


@pytest.fixture
def world():
    space = make_space("fb-profile")
    return space, make_person("fb-owner", space), make_person("fb-other", space)


@pytest.mark.parametrize("scope", ["space", "global"])
def test_a_timeline_entry_is_edited_by_its_owner_hidden_from_others_and_gone_after_delete(world, scope):
    space, owner, other = world
    client, thief = client_for(owner), client_for(other)
    created = client.post(_url(scope, space, "timeline"), {"kind": "experience", "title": "Maker", "organization": "Lab",
                                                           "start": "2025-01-01"}, format="json")
    assert created.status_code == 201
    pk = created.data["id"]
    detail = _url(scope, space, "timeline-detail", pk)
    edited = client.patch(detail, {"title": "Senior maker"}, format="json")
    assert edited.status_code == 200 and AccountTimelineEntry.objects.get(pk=pk).title == "Senior maker"
    missing = thief.patch(_url(scope, space, "timeline-detail", 999999), {"title": "x"}, format="json")
    foreign = thief.patch(detail, {"title": "Stolen"}, format="json")
    assert (foreign.status_code, foreign.data) == (missing.status_code, missing.data) and foreign.status_code == 404
    gone_missing = thief.delete(_url(scope, space, "timeline-detail", 999999))
    gone_foreign = thief.delete(detail)
    assert (gone_foreign.status_code, gone_foreign.data) == (gone_missing.status_code, gone_missing.data)
    assert AccountTimelineEntry.objects.get(pk=pk).title == "Senior maker"
    assert client.delete(detail).status_code == 204
    for late in (client.patch(detail, {"title": "Late"}, format="json"), client.delete(detail)):
        assert (late.status_code, late.data["code"]) == (404, "not_found")
    assert not AccountTimelineEntry.objects.filter(pk=pk).exists()


@pytest.mark.parametrize("scope", ["space", "global"])
def test_an_achievement_is_edited_by_its_owner_and_someone_elses_answers_like_a_missing_one_and_is_untouched(world, scope):
    space, owner, other = world
    client, thief = client_for(owner), client_for(other)
    created = client.post(_url(scope, space, "achievements"), {"title": "Mine"}, format="json")
    assert created.status_code == 201
    pk = created.data["id"]
    detail = _url(scope, space, "achievement-detail", pk)
    assert client.patch(detail, {"issuer": "Club"}, format="json").status_code == 200
    for verb, body in (("patch", {"title": "Stolen"}), ("delete", None)):
        call = lambda url: getattr(thief, verb)(url, body, format="json") if body else getattr(thief, verb)(url)  # noqa: E731
        missing = call(_url(scope, space, "achievement-detail", 999999))
        foreign = call(detail)
        assert (foreign.status_code, foreign.data) == (missing.status_code, missing.data) and foreign.status_code == 404
    row = ProfileAchievement.objects.get(pk=pk)
    assert (row.title, row.issuer) == ("Mine", "Club")
    assert client.delete(detail).status_code == 204
    again = client.delete(detail)
    assert (again.status_code, again.data["code"]) == (404, "not_found")


def test_clearing_the_account_image_clears_only_the_callers_avatar_and_clearing_twice_changes_nothing(world, storage):  # noqa: F811
    _space, owner, other = world
    url = reverse("member-global-profile-image")
    body = {"filename": "me.png", "content_type": "image/png"}
    keys = {}
    for who in (owner, other):
        keys[who.pk] = client_for(who).post(url, body, format="json").data["object_key"]
        assert client_for(who).put(url, {"object_key": keys[who.pk]}, format="json").status_code == 200
    cleared = client_for(other).delete(url)
    assert cleared.status_code == 200 and not cleared.data["avatar_url"]
    assert AccountProfile.objects.get(user=other).avatar_key == ""
    assert AccountProfile.objects.get(user=owner).avatar_key == keys[owner.pk]
    again = client_for(other).delete(url)
    assert again.status_code == 200 and not again.data["avatar_url"]
    assert AccountProfile.objects.get(user=owner).avatar_key == keys[owner.pk]
    unknown = client_for(owner).delete(url + "?project_id=999999")
    assert unknown.status_code == 400 and "project_id" in unknown.data
    assert AccountProfile.objects.get(user=owner).avatar_key == keys[owner.pk]
