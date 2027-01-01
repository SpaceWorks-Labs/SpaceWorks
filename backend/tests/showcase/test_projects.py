"""Member projects: draft/publish, links, teammates on every profile, banner and gallery (decisions 978-982)."""
from types import SimpleNamespace

import pytest

from apps.audit.models import AuditLog
from apps.inventory import public_image_storage
from apps.makerspaces.account_profile import account_profile_for
from apps.makerspaces.models import AccountProject, PublicHandle
from apps.makerspaces.models_showcase import ProjectImage, ProjectTeammate

from .conftest import client_for, make_person, make_space

pytestmark = pytest.mark.django_db
PROJECTS = "/api/v1/member/projects"
PUBLIC = "/api/v1/public/profiles/{}/"


def create(user, **fields):
    response = client_for(user).post(PROJECTS, {"title": "Robot arm", **fields}, format="json")
    assert response.status_code == 201, response.data
    return response.data


def card_titles(handle):
    return [p["title"] for p in client_for().get(PUBLIC.format(handle)).data["projects"]]


def test_new_project_is_a_draft_until_published(ada):
    project = create(ada)
    assert project["public_visible"] is False
    handle = PublicHandle.objects.get(user=ada).handle
    assert card_titles(handle) == []
    assert client_for(ada).patch(f"{PROJECTS}/{project['id']}", {"public_visible": True}, format="json").status_code == 200
    assert card_titles(handle) == ["Robot arm"]
    audits = AuditLog.objects.filter(actor=ada).values_list("action", flat=True)
    assert "member.project_created" in audits and "member.project_updated" in audits


def test_links_accept_http_and_https_only(ada):
    ok = create(ada, links=[{"label": "Repo", "url": "https://example.test/r"},
                            {"label": "Old", "url": "http://example.test/o"}])
    assert [link["url"] for link in ok["links"]] == ["https://example.test/r", "http://example.test/o"]
    for bad in ("javascript:alert(1)", "ftp://example.test/x", "https://user:pw@example.test/", "not a url", "//x.test"):
        response = client_for(ada).post(PROJECTS, {"title": "Bad", "links": [{"label": "x", "url": bad}]},
                                        format="json")
        assert response.status_code == 400, bad
    assert AccountProject.objects.filter(title="Bad").count() == 0


def test_dates_and_status_are_validated(ada):
    response = client_for(ada).post(PROJECTS, {"title": "T", "started_on": "2026-02-01", "finished_on": "2026-01-01"},
                                    format="json")
    assert response.status_code == 400
    assert client_for(ada).post(PROJECTS, {"title": "T", "status": "nope"}, format="json").status_code == 400
    assert create(ada, status="completed", started_on="2026-01-01")["status"] == "completed"


def test_teammate_sees_project_on_their_profile_and_public_card(ada, grace):
    project = create(ada, public_visible=True)
    response = client_for(ada).post(f"{PROJECTS}/{project['id']}/teammates", {"account_id": grace.pk}, format="json")
    assert response.status_code == 200
    assert [t["display_name"] for t in response.data["teammates"]] == ["Grace"]
    # Shows at once on the teammate's own profile and their public page; no confirm step.
    assert [p["title"] for p in client_for(grace).get("/api/v1/member/profile").data["projects"]] == ["Robot arm"]
    assert card_titles(PublicHandle.objects.get(user=grace).handle) == ["Robot arm"]
    assert [p["id"] for p in client_for(grace).get(PROJECTS).data["results"]] == [project["id"]]
    assert ProjectTeammate.objects.get().added_by_id == ada.pk


def test_draft_shows_to_teammate_only_in_their_editor_not_their_public_page(ada, grace):
    project = create(ada)
    client_for(ada).post(f"{PROJECTS}/{project['id']}/teammates", {"account_id": grace.pk}, format="json")
    assert card_titles(PublicHandle.objects.get(user=grace).handle) == []
    assert [p["id"] for p in client_for(grace).get(PROJECTS).data["results"]] == [project["id"]]


def test_teammate_can_edit_but_not_delete_or_manage_the_team(ada, grace):
    project = create(ada)
    url = f"{PROJECTS}/{project['id']}"
    client_for(ada).post(f"{url}/teammates", {"account_id": grace.pk}, format="json")
    mate = client_for(grace)
    assert mate.patch(url, {"title": "Renamed"}, format="json").data["title"] == "Renamed"
    assert mate.delete(url).status_code == 403
    assert mate.post(f"{url}/teammates", {"account_id": ada.pk}, format="json").status_code == 403
    assert mate.delete(f"{url}/teammates/{ada.pk}").status_code in (403, 404)
    assert AccountProject.objects.filter(pk=project["id"]).exists()


def test_teammate_can_leave_and_owner_can_remove(ada, grace):
    project = create(ada, public_visible=True)
    url = f"{PROJECTS}/{project['id']}"
    client_for(ada).post(f"{url}/teammates", {"account_id": grace.pk}, format="json")
    assert client_for(grace).delete(f"{url}/teammates/{grace.pk}").status_code == 204
    assert card_titles(PublicHandle.objects.get(user=grace).handle) == []
    assert client_for(grace).get(url).status_code == 404
    # SECFIX-JOIN F-4: leaving blocks the owner until the person lifts it, so the re-add needs the block lifted first.
    assert client_for(ada).post(f"{url}/teammates", {"account_id": grace.pk}, format="json").status_code == 400
    assert client_for(grace).delete(f"/api/v1/member/project-notices/blocks/{ada.pk}").status_code == 204
    client_for(ada).post(f"{url}/teammates", {"account_id": grace.pk}, format="json")
    assert client_for(ada).delete(f"{url}/teammates/{grace.pk}").status_code == 200
    assert ProjectTeammate.objects.count() == 0


def test_outsider_and_non_sharing_person_are_refused(ada, stranger):
    project = create(ada)
    url = f"{PROJECTS}/{project['id']}"
    other = create(stranger, title="Not yours")
    assert client_for(stranger).get(url).status_code == 404
    assert client_for(stranger).patch(url, {"title": "x"}, format="json").status_code == 404
    assert client_for(stranger).delete(url).status_code == 404
    assert client_for(ada).get(f"{PROJECTS}/{other['id']}").status_code == 404
    loner = make_person("loner")
    for target in (loner.pk, ada.pk, 987654321):
        response = client_for(ada).post(f"{url}/teammates", {"account_id": target}, format="json")
        assert response.status_code == 400, target
    assert client_for(ada).post(f"{url}/teammates", {}, format="json").status_code == 400


def test_teammate_search_finds_people_in_my_spaces_only(ada, grace):
    make_person("graham", display_name="Graham Hidden")  # in no shared space
    response = client_for(ada).get(f"{PROJECTS}/teammate-search", {"q": "gra"})
    assert [r["display_name"] for r in response.data["results"]] == ["Grace"]
    assert client_for(ada).get(f"{PROJECTS}/teammate-search", {"q": "g"}).data["results"] == []
    assert client_for().get(f"{PROJECTS}/teammate-search", {"q": "gra"}).status_code == 401


def test_delete_removes_project_from_every_profile(ada, grace):
    project = create(ada, public_visible=True)
    url = f"{PROJECTS}/{project['id']}"
    client_for(ada).post(f"{url}/teammates", {"account_id": grace.pk}, format="json")
    assert client_for(ada).delete(url).status_code == 204
    assert card_titles(PublicHandle.objects.get(user=grace).handle) == []


@pytest.fixture
def storage(monkeypatch):
    """The object store is the one thing faked: size, finalize and the content sniff."""
    monkeypatch.setattr(public_image_storage, "object_size", lambda key: 1000)
    monkeypatch.setattr(public_image_storage, "finalize_upload", lambda key: SimpleNamespace(status="ok"))
    monkeypatch.setattr(public_image_storage, "sniff_is_valid_image", lambda key: True)
    monkeypatch.setattr(public_image_storage, "delete_object", lambda key: None)
    monkeypatch.setattr(public_image_storage, "release_public_image_on_commit", lambda space, key, *_rest: None)


def key_for(space, name):
    return f"member/{space.pk}/{name}.png"


def test_banner_and_gallery_upload_and_clear(ada, grace, space_a, storage):
    project = create(ada, public_visible=True)
    url = f"{PROJECTS}/{project['id']}"
    client_for(ada).post(f"{url}/teammates", {"account_id": grace.pk}, format="json")
    client = client_for(ada)
    banner = client.put(f"{url}/banner", {"object_key": key_for(space_a, "banner")}, format="json")
    assert banner.status_code == 200 and banner.data["image_url"].endswith(key_for(space_a, "banner"))
    # A teammate may add gallery images; the key is minted in a space the teammate belongs to.
    gallery = client_for(grace).post(f"{url}/gallery", {"object_key": key_for(space_a, "one"), "caption": "Top"},
                                     format="json")
    assert gallery.status_code == 201 and gallery.data["gallery"][0]["caption"] == "Top"
    public = client_for().get(PUBLIC.format(PublicHandle.objects.get(user=ada).handle)).data["projects"][0]
    assert public["image_url"].endswith("banner.png") and public["gallery"][0]["caption"] == "Top"
    image_id = gallery.data["gallery"][0]["id"]
    assert client.delete(f"{url}/gallery/{image_id}").status_code == 200
    assert ProjectImage.objects.count() == 0
    assert client.delete(f"{url}/banner").data["image_url"] is None
    assert AuditLog.objects.filter(action="member.project_image_changed").count() == 4


def test_image_key_rules(ada, grace, space_a, storage):
    project = create(ada)
    url = f"{PROJECTS}/{project['id']}"
    client = client_for(ada)
    assert client.post(f"{url}/gallery", {"object_key": key_for(space_a, "one")}, format="json").status_code == 201
    # The same key can never be attached twice (banner or gallery).
    assert client.post(f"{url}/gallery", {"object_key": key_for(space_a, "one")}, format="json").status_code == 400
    assert client.put(f"{url}/banner", {"object_key": key_for(space_a, "one")}, format="json").status_code == 400
    # A key minted in a space the caller does not belong to, and an unsafe key, are refused.
    elsewhere = make_space("space-c")
    assert client.put(f"{url}/banner", {"object_key": key_for(elsewhere, "x")}, format="json").status_code == 400
    assert client.put(f"{url}/banner", {"object_key": f"member/{space_a.pk}/../x.png"}, format="json").status_code == 400
    # Not the owner or a teammate: 404 before anything is read.
    assert client_for(grace).post(f"{url}/gallery", {"object_key": key_for(space_a, "two")},
                                  format="json").status_code == 404


def test_gallery_is_capped(ada, space_a, storage):
    project = create(ada)
    client = client_for(ada)
    for index in range(12):
        assert client.post(f"{PROJECTS}/{project['id']}/gallery",
                           {"object_key": key_for(space_a, f"g{index}")}, format="json").status_code == 201
    assert client.post(f"{PROJECTS}/{project['id']}/gallery",
                       {"object_key": key_for(space_a, "g13")}, format="json").status_code == 400


def test_invalid_image_is_refused(ada, space_a, storage, monkeypatch):
    project = create(ada)
    monkeypatch.setattr(public_image_storage, "sniff_is_valid_image", lambda key: False)
    response = client_for(ada).put(f"{PROJECTS}/{project['id']}/banner", {"object_key": key_for(space_a, "x")},
                                   format="json")
    assert response.status_code == 400 and not AccountProject.objects.get(pk=project["id"]).image_key


def test_profile_owner_payload_lists_owned_and_joined_projects(ada, grace):
    create(grace, title="Mine")
    joined = create(ada, title="Joined")
    client_for(ada).post(f"{PROJECTS}/{joined['id']}/teammates", {"account_id": grace.pk}, format="json")
    titles = [p["title"] for p in client_for(grace).get("/api/v1/member/profile").data["projects"]]
    assert sorted(titles) == ["Joined", "Mine"]
    assert account_profile_for(grace).projects.count() == 1
