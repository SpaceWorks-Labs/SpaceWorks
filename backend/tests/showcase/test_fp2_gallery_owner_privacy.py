from datetime import timedelta

import pytest
from django.utils import timezone

from apps.makerspaces.account_profile import account_profile_for
from apps.makerspaces.models import AccountProfile, GuardianConsent, GuardianConsentTerms, MakerspaceMembership, MinorProfile
from apps.makerspaces.models_showcase import ProjectTeammate
from apps.makerspaces.showcase_directory import _shared_gallery_projects
from tests.accounts.account_factories import make_membership

from .conftest import make_person
from .test_directory import gallery, project

pytestmark = pytest.mark.django_db


@pytest.fixture
def shared_project(stranger, grace):
    account_profile_for(grace)
    row = project(stranger, "Shared project")
    ProjectTeammate.objects.create(project=row, user=grace)
    return row


def shared_gallery(space):
    members = MakerspaceMembership.objects.filter(
        makerspace=space, status="active", user__is_active=True).values("user_id")
    visible = AccountProfile.objects.filter(user_id__in=members, is_visible=True, show_projects=True)
    return _shared_gallery_projects(space, members, visible)


@pytest.mark.parametrize("field", ["is_visible", "show_projects"])
def test_gallery_respects_owner_visibility_on_teammate_projects(space_a, grace, shared_project, field):
    make_membership(shared_project.profile.user, space_a)
    AccountProfile.objects.filter(pk=shared_project.profile_id).update(**{field: False})
    response = gallery(space_a, grace)
    assert response.status_code == 200
    assert (response.data["count"], response.data["results"]) == (0, [])


def test_gallery_keeps_a_co_member_minors_project_for_members_of_their_space(
    space_a, grace, stranger, shared_project,
):
    make_membership(stranger, space_a)
    MinorProfile.objects.create(makerspace=space_a, user=stranger, declared_under_age=True)
    response = gallery(space_a, grace)
    assert response.status_code == 200
    assert response.data["count"] == 1
    assert [row["id"] for row in response.data["results"]] == [shared_project.pk]


def test_gallery_excludes_a_nonmember_owners_project_through_a_teammate(space_a, grace, stranger, shared_project):
    assert not stranger.makerspace_memberships.filter(makerspace=space_a).exists()
    response = gallery(space_a, grace)
    assert response.status_code == 200
    assert (response.data["count"], response.data["results"]) == (0, [])


def test_gallery_excludes_a_nonmember_owners_project_with_a_minor_teammate_outside_the_space(
    space_a, space_b, grace, shared_project,
):
    teammate = make_person("minor-teammate", space_b)
    MinorProfile.objects.create(makerspace=space_b, user=teammate, declared_under_age=True)
    ProjectTeammate.objects.create(project=shared_project, user=teammate)
    response = gallery(space_a, grace)
    assert response.status_code == 200
    assert (response.data["count"], response.data["results"]) == (0, [])


def test_gallery_includes_a_project_with_an_active_local_team_and_current_guardian_consent(
    space_a, ada, grace, stranger, shared_project,
):
    make_membership(stranger, space_a)
    ProjectTeammate.objects.create(project=shared_project, user=ada)
    profile = MinorProfile.objects.create(makerspace=space_a, user=ada, declared_under_age=True)
    # The owner path can admit this project either way, so exercise the teammate branch directly too.
    assert not shared_gallery(space_a).filter(pk=shared_project.pk).exists()
    terms = GuardianConsentTerms.objects.create(makerspace=space_a, body="Guardian terms", version="v1")
    now = timezone.now()
    GuardianConsent.objects.create(
        makerspace=space_a, profile=profile, terms=terms, terms_version="v1", method="staff_recorded",
        signed_name="Guardian", recorded_by=grace, signed_at=now, valid_until=now + timedelta(days=30),
    )
    assert shared_gallery(space_a).filter(pk=shared_project.pk).exists()
    response = gallery(space_a, grace)
    assert response.status_code == 200
    assert response.data["count"] == 1
    assert [row["id"] for row in response.data["results"]] == [shared_project.pk]


def test_an_outside_teammate_disqualifies_only_the_shared_path(space_a, space_b, grace, stranger, shared_project):
    make_membership(stranger, space_a)
    assert shared_gallery(space_a).filter(pk=shared_project.pk).exists()
    ProjectTeammate.objects.create(project=shared_project, user=make_person("outside-teammate", space_b))
    assert not shared_gallery(space_a).filter(pk=shared_project.pk).exists()
    response = gallery(space_a, grace)
    assert response.status_code == 200
    assert response.data["count"] == 1
    assert [row["id"] for row in response.data["results"]] == [shared_project.pk]
