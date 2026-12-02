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
    assert mate.patch(url, {"public_visible": True}, format="json").status_code == 403
    assert AccountProject.objects.get(pk=project["id"]).public_visible is False
    assert client_for(ada).patch(url, {"public_visible": True}, format="json").status_code == 200
    assert mate.patch(url, {"public_visible": False}, format="json").status_code == 403
    assert AccountProject.objects.get(pk=project["id"]).public_visible is True
    # Content edits stay open to the teammate, and an unchanged echo of the flag is not a publish attempt.
    edited = mate.patch(url, {"title": "Renamed", "public_visible": True}, format="json")
    assert edited.status_code == 200 and edited.data["title"] == "Renamed"
