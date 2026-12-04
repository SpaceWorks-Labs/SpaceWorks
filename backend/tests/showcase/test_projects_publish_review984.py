"""REVIEW-984 #14: a teammate edits a project's content but only the owner publishes or unpublishes it."""
import pytest

from apps.makerspaces.models import AccountProject

from .conftest import client_for
from .test_projects import PROJECTS, create

pytestmark = pytest.mark.django_db


def test_a_teammate_cannot_publish_or_unpublish_the_owners_project(ada, grace):
    project = create(ada)  # a draft
    url = f"{PROJECTS}/{project['id']}"
    client_for(ada).post(f"{url}/teammates", {"account_id": grace.pk}, format="json")
    mate = client_for(grace)
    publish = mate.patch(url, {"public_visible": True}, format="json")
    assert publish.status_code == 403
    assert publish.data["code"] == "permission_denied"
    assert AccountProject.objects.get(pk=project["id"]).public_visible is False
    assert client_for(ada).patch(url, {"public_visible": True}, format="json").status_code == 200
    unpublish = mate.patch(url, {"public_visible": False}, format="json")
    assert unpublish.status_code == 403
    assert unpublish.data["code"] == "permission_denied"
    assert AccountProject.objects.get(pk=project["id"]).public_visible is True
    # Content edits stay open to the teammate, and an unchanged echo of the flag is not a publish attempt.
    edited = mate.patch(url, {"title": "Renamed", "public_visible": True}, format="json")
    assert edited.status_code == 200 and edited.data["title"] == "Renamed"


def test_teammate_content_edit_omits_publication_and_keeps_latest_owner_setting(ada, grace):
    project = create(ada)
    url = f"{PROJECTS}/{project['id']}"
    owner = client_for(ada)
    added = owner.post(f"{url}/teammates", {"account_id": grace.pk}, format="json")
    assert added.status_code == 200
    published = owner.patch(url, {"public_visible": True}, format="json")
    assert published.status_code == 200

    edited = client_for(grace).patch(url, {"title": "Robot arm v2"}, format="json")
    assert edited.status_code == 200
    assert edited.data["title"] == "Robot arm v2"
    assert edited.data["public_visible"] is True
    assert AccountProject.objects.get(pk=project["id"]).public_visible is True
