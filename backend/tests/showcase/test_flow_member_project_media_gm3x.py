"""GAP-MEMBER3B (1150, 1169): project banner, gallery and invitation routes after delete, for a stranger, and anonymous.

Closed = the project was deleted (every media route is the exact 404). Someone else's project, an unknown one and a
project the caller was never added to answer byte-identically; an invitation or block that is not the caller's own is
the missing 404 too; anonymous callers are the exact 401.
"""
import pytest

from apps.makerspaces.models_showcase import ProjectImage

from .conftest import client_for
from .test_projects import PROJECTS, create, key_for, storage  # noqa: F401

pytestmark = pytest.mark.django_db
NOTICES = "/api/v1/member/project-notices"


def _media_calls(url, space, image_id=1):
    return (("put", f"{url}/banner", {"object_key": key_for(space, "banner")}), ("delete", f"{url}/banner", None),
            ("post", f"{url}/gallery", {"object_key": key_for(space, "one")}), ("delete", f"{url}/gallery/{image_id}", None))


def test_media_routes_of_a_deleted_project_are_the_exact_404_and_attach_nothing(ada, space_a, storage):
    project = create(ada)
    url = f"{PROJECTS}/{project['id']}"
    assert client_for(ada).delete(url).status_code == 204
    for verb, path, body in _media_calls(url, space_a):
        response = getattr(client_for(ada), verb)(path, body, format="json")
        assert (response.status_code, response.data["code"]) == (404, "not_found"), (verb, path)
    assert ProjectImage.objects.count() == 0


def test_someone_elses_project_answers_exactly_like_a_missing_one_on_every_media_route(ada, stranger, space_b, storage):
    project = create(ada)
    url = f"{PROJECTS}/{project['id']}"
    for (verb, path, body), (_, ghost_path, _) in zip(_media_calls(url, space_b), _media_calls(f"{PROJECTS}/999999", space_b)):
        theirs = getattr(client_for(stranger), verb)(path, body, format="json")
        missing = getattr(client_for(stranger), verb)(ghost_path, body, format="json")
        assert theirs.status_code == missing.status_code == 404 and theirs.data == missing.data, (verb, path)
    assert ProjectImage.objects.count() == 0


def test_anonymous_gets_401_on_every_media_and_notice_route(ada, space_a, storage):
    project = create(ada)
    url = f"{PROJECTS}/{project['id']}"
    anon = client_for()
    for verb, path, body in (*_media_calls(url, space_a), ("post", NOTICES, None), ("post", f"{NOTICES}/invites/1", None),
                             ("delete", f"{NOTICES}/invites/1", None), ("delete", f"{NOTICES}/blocks/{ada.pk}", None)):
        assert getattr(anon, verb)(path, body, format="json").status_code == 401, (verb, path)


def test_an_invitation_or_block_that_is_not_the_callers_is_the_exact_missing_404_and_unchanged(ada, grace, monkeypatch):
    from apps.makerspaces import showcase_teammate_consent as consent
    monkeypatch.setattr(consent, "is_minor", lambda person: True)
    project = create(ada)
    assert client_for(ada).post(f"{PROJECTS}/{project['id']}/teammates", {"account_id": grace.pk}, format="json").status_code == 200
    assert [row["project_id"] for row in client_for(grace).get(NOTICES).data["invites"]] == [project["id"]]
    # ada was never invited to her own project: the invitation is grace's, so for ada it does not exist.
    for verb in ("post", "delete"):
        mine = getattr(client_for(ada), verb)(f"{NOTICES}/invites/{project['id']}")
        missing = getattr(client_for(ada), verb)(f"{NOTICES}/invites/999999")
        assert mine.status_code == missing.status_code == 404 and mine.data == missing.data, verb
    assert [row["project_id"] for row in client_for(grace).get(NOTICES).data["invites"]] == [project["id"]]
    no_block = client_for(grace).delete(f"{NOTICES}/blocks/{ada.pk}")
    missing_block = client_for(grace).delete(f"{NOTICES}/blocks/999999")
    assert no_block.status_code == missing_block.status_code == 404 and no_block.data == missing_block.data
