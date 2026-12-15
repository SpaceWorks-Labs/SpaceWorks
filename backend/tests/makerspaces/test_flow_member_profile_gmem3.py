"""GAP-MEMBER3 (decisions 1150, 1169): edit-flow states of the member profile content routes.

The same three rows (self-reported achievements, timeline entries, the public handle) exist twice: per membership
(`/member/makerspaces/<id>/profile/...`) and on the global account profile (`/member/profile/...`). Live = the row
exists and the owner edits it; closed = the row was deleted (an edit is the exact 404), or it belongs to someone else
(which must answer byte-identically to a missing row).
"""
import pytest
from rest_framework.test import APIClient

from apps.makerspaces.models import AccountTimelineEntry, ProfileAchievement
from tests.parity_0120.profile_2.conftest import client_for, make_person, make_space

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def platform_host(settings):
    settings.INFRA_HOSTS = {*settings.INFRA_HOSTS, "testserver"}


@pytest.fixture
def world():
    space = make_space("gmem3-profile")
    return space, make_person("gmem3-owner", space), make_person("gmem3-other", space)


def _bases(space):
    return {"space": f"/api/v1/member/makerspaces/{space.pk}/profile", "global": "/api/v1/member/profile"}


@pytest.mark.parametrize("scope", ["space", "global"])
def test_an_achievement_is_created_edited_deleted_and_a_second_delete_is_the_exact_404(world, scope):
    space, owner, _other = world
    base = _bases(space)[scope] + "/achievements"
    client = client_for(owner)
    created = client.post(base, {"title": "Won a thing", "url": "https://example.test/x"}, format="json")
    assert created.status_code == 201
    detail = f"{base}/{created.data['id']}"
    assert client.patch(detail, {"issuer": "Club"}, format="json").status_code == 200
    assert client.delete(detail).status_code == 204
    for call in (client.patch(detail, {"issuer": "Late"}, format="json"), client.delete(detail)):
        assert (call.status_code, call.data["code"]) == (404, "not_found")
    assert not ProfileAchievement.objects.filter(pk=created.data["id"]).exists()


@pytest.mark.parametrize("scope", ["space", "global"])
def test_someone_elses_achievement_answers_exactly_like_a_missing_one_and_is_untouched(world, scope):
    space, owner, other = world
    base = _bases(space)[scope] + "/achievements"
    mine = client_for(owner).post(base, {"title": "Mine"}, format="json").data["id"]
    thief = client_for(other)
    for verb, body in (("patch", {"title": "Stolen"}), ("delete", None)):
        missing = getattr(thief, verb)(f"{base}/999999", body, format="json")
        foreign = getattr(thief, verb)(f"{base}/{mine}", body, format="json")
        assert missing.status_code == foreign.status_code == 404
        assert missing.data == foreign.data
    assert ProfileAchievement.objects.get(pk=mine).title == "Mine"


@pytest.mark.parametrize("scope", ["space", "global"])
def test_a_timeline_entry_is_created_edited_deleted_and_an_edit_after_delete_is_the_exact_404(world, scope):
    space, owner, other = world
    base = _bases(space)[scope] + "/timeline"
    client = client_for(owner)
    created = client.post(base, {"kind": "experience", "title": "Maker", "organization": "Lab", "start": "2025-01-01"}, format="json")
    assert created.status_code == 201
    detail = f"{base}/{created.data['id']}"
    assert client.patch(detail, {"title": "Senior maker"}, format="json").status_code == 200
    thief = client_for(other)
    missing = thief.patch(f"{base}/999999", {"title": "x"}, format="json")
    foreign = thief.patch(detail, {"title": "Stolen"}, format="json")
    assert missing.status_code == foreign.status_code == 404 and missing.data == foreign.data
    assert client.delete(detail).status_code == 204
    for call in (client.patch(detail, {"title": "Late"}, format="json"), client.delete(detail)):
        assert (call.status_code, call.data["code"]) == (404, "not_found")
    assert not AccountTimelineEntry.objects.filter(pk=created.data["id"]).exists()


@pytest.mark.parametrize("scope", ["space", "global"])
def test_the_handle_is_claimed_released_reclaimed_and_a_taken_handle_is_refused(world, scope):
    space, owner, other = world
    base = _bases(space)[scope] + "/handle"
    first = client_for(owner).post(base, {"handle": "gmem3-first"}, format="json")
    assert first.status_code == 200
    taken = client_for(other).post(base, {"handle": "gmem3-first"}, format="json")
    assert taken.status_code == 400
    assert client_for(owner).delete(base).status_code == 204
    assert client_for(owner).post(base, {"handle": "gmem3-first"}, format="json").status_code == 200


def test_a_non_member_addressing_a_space_profile_gets_exactly_what_an_unknown_space_gets(world):
    space, _owner, _other = world
    outsider = client_for(make_person("gmem3-outsider"))
    calls = (("post", "/achievements", {"title": "x"}), ("post", "/timeline", {"kind": "experience", "title": "x", "start": "2025-01-01"}),
             ("post", "/handle", {"handle": "gmem3-outsider-h"}), ("delete", "/handle", None))
    for verb, suffix, body in calls:
        real = getattr(outsider, verb)(f"/api/v1/member/makerspaces/{space.pk}/profile{suffix}", body, format="json")
        unknown = getattr(outsider, verb)(f"/api/v1/member/makerspaces/{10 ** 9}/profile{suffix}", body, format="json")
        assert (real.status_code, unknown.status_code) == (404, 404), suffix
        assert real.data == unknown.data == {"detail": "Not found.", "code": "not_found"}, suffix
    assert not ProfileAchievement.objects.exists()
