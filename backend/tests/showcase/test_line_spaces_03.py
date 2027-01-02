"""Regression coverage for showcase access, writes and collection queries."""

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from apps.makerspaces import showcase_images, showcase_project_write
from apps.makerspaces.account_profile import account_profile_for
from apps.makerspaces.models import AccountProfile, AccountProject, MakerspaceMembership
from apps.makerspaces.models_showcase import MAX_TEAMMATES, ProjectImage, ProjectInvite, ProjectTeammate

from .conftest import client_for, make_person
from .test_directory import directory, gallery, project, skills
from .test_projects import PROJECTS, create, key_for, storage  # noqa: F401

pytestmark = pytest.mark.django_db


@pytest.mark.parametrize("first_holder", ["banner", "gallery"])
def test_gallery_rechecks_an_image_attached_after_vetting(ada, space_a, storage, monkeypatch, first_holder):
    url = f"{PROJECTS}/{create(ada)['id']}"
    client = client_for(ada)
    key = key_for(space_a, "shared")
    attach = client.put if first_holder == "banner" else client.post
    result = attach(f"{url}/{first_holder}", {"object_key": key}, format="json")
    assert result.status_code == (200 if first_holder == "banner" else 201)
    # Simulate both requests having passed the unlocked vetting check.
    monkeypatch.setattr(showcase_images, "vet_key", lambda *args: None)
    refused = client.post(f"{url}/gallery", {"object_key": key}, format="json")
    assert (refused.status_code, refused.data["object_key"].code) == (400, "invalid")
    assert ProjectImage.objects.filter(image_key=key).count() == (first_holder == "gallery")


@pytest.mark.parametrize(("verb", "part"), [("put", "banner"), ("post", "gallery")])
def test_unicode_digit_in_image_namespace_returns_field_error(ada, storage, verb, part):
    url = f"{PROJECTS}/{create(ada)['id']}/{part}"
    response = getattr(client_for(ada), verb)(url, {"object_key": "member/\u00b2/x.png"}, format="json")
    assert (response.status_code, response.data["object_key"].code) == (400, "invalid")
    assert "outside your makerspaces" in response.data["object_key"]


def test_project_delete_acquires_profile_lock_before_project_lock(ada, monkeypatch):
    row = project(ada, "Banner")
    lock_profile = AccountProfile.objects.select_for_update
    editable = showcase_project_write.editable_project
    locks = []

    def profile_lock(*args, **kwargs):
        locks.append("profile")
        return lock_profile(*args, **kwargs)

    def editable_project(*args, **kwargs):
        if kwargs.get("lock"):
            locks.append("project")
        return editable(*args, **kwargs)

    monkeypatch.setattr(AccountProfile.objects, "select_for_update", profile_lock)
    monkeypatch.setattr(showcase_project_write, "editable_project", editable_project)
    showcase_project_write.delete_project(ada, row.pk)
    assert locks == ["profile", "project"]
    assert not AccountProject.objects.filter(pk=row.pk).exists()


def test_accepting_invitation_at_teammate_cap_preserves_invitation(ada, grace):
    row = project(ada, "Full team")
    for number in range(MAX_TEAMMATES):
        ProjectTeammate.objects.create(project=row, user=make_person(f"full-team-{number}"))
    invite = ProjectInvite.objects.create(project=row, user=grace, invited_by=ada)
    response = client_for(grace).post(f"/api/v1/member/project-notices/invites/{row.pk}")
    assert (response.status_code, response.data["account_id"].code) == (400, "invalid")
    assert row.teammates.count() == MAX_TEAMMATES
    assert ProjectInvite.objects.filter(pk=invite.pk).exists()


def test_staff_cannot_probe_hidden_profile_skills(space_a, ada, manager):
    skills(ada, ("Welding", 2), show_skills=False)
    membership = MakerspaceMembership.objects.get(makerspace=space_a, user=ada)
    path = reverse("admin-showcase-hides", kwargs={"makerspace_id": space_a.pk})
    client = client_for(manager)
    body = {"kind": "skill", "membership_id": membership.pk}
    hidden = client.post(path, {**body, "skill_key": "welding"}, format="json")
    absent = client.post(path, {**body, "skill_key": "pottery"}, format="json")
    assert (hidden.status_code, hidden.data["code"]) == (404, "not_found")
    assert (absent.status_code, absent.data) == (hidden.status_code, hidden.data)


@pytest.mark.parametrize("suggestions", [False, True])
def test_skills_queries_do_not_grow_with_matching_members(space_a, ada, grace, suggestions):
    skills(ada, ("Welding", 3))
    skills(grace, ("Welding", 2))
    client = client_for(ada)
    path = f"/api/v1/member/makerspaces/{space_a.pk}/skills"
    if suggestions:
        path += "/suggestions"
    client.get(path)  # one-time reads of a first request are not growth
    with CaptureQueriesContext(connection) as few:
        first = client.get(path)
    for n in range(28):
        skills(make_person(f"weld-{n}", space_a), ("Welding", 1))
    with CaptureQueriesContext(connection) as many:
        later = client.get(path)
    assert first.status_code == later.status_code == 200
    assert len(many) == len(few)
    if suggestions:
        assert later.data["results"] == ["Welding"]
    else:
        assert len(later.data["results"]) == 24


def test_gallery_queries_do_not_grow_with_owners_and_teammates(space_a, ada, grace):
    first = project(ada, "First")
    ProjectTeammate.objects.create(project=first, user=grace)
    gallery(space_a, ada)  # one-time reads of a first request are not growth
    with CaptureQueriesContext(connection) as few:
        first_response = gallery(space_a, ada)
    for n in range(10):
        owner = make_person(f"project-owner-{n}", space_a)
        account_profile_for(owner)
        row = project(owner, f"Build {n}")
        ProjectTeammate.objects.create(project=row, user=grace)
    with CaptureQueriesContext(connection) as many:
        later = gallery(space_a, ada)
    assert first_response.status_code == later.status_code == 200
    assert len(later.data["results"]) == 11
    assert len(many) == len(few)
