"""GAP-MEMBER3 (decisions 1150, 1169): edit-flow states of the member project routes.

Live = the project exists and its owner edits it; closed = it was deleted (every further edit is the exact 404). Someone
else's project, or an unknown one, answers byte-identically.
"""
import pytest

from apps.makerspaces.models import AccountProject
from apps.makerspaces.models_showcase import ProjectTeammate

from .conftest import client_for
from .test_projects import PROJECTS, create

pytestmark = pytest.mark.django_db


def test_a_deleted_project_answers_the_exact_404_to_every_further_edit_and_the_team_routes(ada, grace):
    project = create(ada)
    url = f"{PROJECTS}/{project['id']}"
    assert client_for(ada).post(f"{url}/teammates", {"account_id": grace.pk}, format="json").status_code == 200
    assert client_for(ada).delete(url).status_code == 204
    assert not AccountProject.objects.filter(pk=project["id"]).exists()
    calls = (("patch", url, {"title": "Late"}), ("delete", url, None),
             ("post", f"{url}/teammates", {"account_id": grace.pk}), ("delete", f"{url}/teammates/{grace.pk}", None))
    for verb, path, body in calls:
        response = getattr(client_for(ada), verb)(path, body, format="json")
        assert (response.status_code, response.data["code"]) == (404, "not_found"), (verb, path)
    assert ProjectTeammate.objects.count() == 0


def test_someone_elses_project_answers_exactly_like_a_missing_one_and_is_untouched(ada, stranger):
    project = create(ada)
    url = f"{PROJECTS}/{project['id']}"
    for verb, body in (("patch", {"title": "Stolen"}), ("delete", None)):
        missing = getattr(client_for(stranger), verb)(f"{PROJECTS}/999999", body, format="json")
        theirs = getattr(client_for(stranger), verb)(url, body, format="json")
        assert missing.status_code == theirs.status_code == 404 and missing.data == theirs.data
    for verb, tail, body in (("post", "/teammates", {"account_id": stranger.pk}), ("delete", f"/teammates/{ada.pk}", None)):
        missing = getattr(client_for(stranger), verb)(f"{PROJECTS}/999999{tail}", body, format="json")
        theirs = getattr(client_for(stranger), verb)(url + tail, body, format="json")
        assert missing.status_code == theirs.status_code == 404 and missing.data == theirs.data
    assert AccountProject.objects.get(pk=project["id"]).title == "Robot arm"
    assert ProjectTeammate.objects.count() == 0


def test_the_owner_edits_a_live_project_and_an_invalid_edit_changes_nothing(ada):
    project = create(ada)
    url = f"{PROJECTS}/{project['id']}"
    assert client_for(ada).patch(url, {"title": "Robot arm v2"}, format="json").data["title"] == "Robot arm v2"
    bad = client_for(ada).patch(url, {"status": "nope"}, format="json")
    assert bad.status_code == 400
    assert AccountProject.objects.get(pk=project["id"]).title == "Robot arm v2"
