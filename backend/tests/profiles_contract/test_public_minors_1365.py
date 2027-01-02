from datetime import timedelta

import pytest
from django.core.cache import cache
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.makerspaces.models import (
    AccountProfile, AccountProject, GuardianConsent, GuardianConsentTerms, MakerspaceMembership, MinorProfile,
)
from apps.makerspaces.models_showcase import ProjectTeammate
from apps.makerspaces.public_profile_handles import claim_handle
from tests.profiles_contract.test_publication import expected_card

pytestmark = pytest.mark.django_db

PUBLIC_PROFILE = "/api/v1/public/profiles/"


@pytest.fixture
def anonymous(settings):
    settings.API_CLIENT_AUTH_REQUIRED = False
    cache.clear()
    return APIClient()


@pytest.fixture(params=[False, True], ids=["no-guardian-consent", "guardian-consent"])
def minor_profile(published, request):
    space = published.membership.makerspace
    user = User.objects.create_user(username="minor-private-login", password="contract-test-password",
                                    display_name="Junior Maker")
    MakerspaceMembership.objects.create(makerspace=space, user=user, status="active", role="custom",
                                        assigned_role=space.roles.get(slug="member"))
    now = timezone.now()
    profile, _ = AccountProfile.objects.update_or_create(user=user, defaults={
        "is_visible": True, "public_visible": True, "public_consented_at": now, "show_projects": True,
    })
    claim_handle(user, "junior.maker")
    minor = MinorProfile.objects.create(makerspace=space, user=user, declared_under_age=True)
    terms = GuardianConsentTerms.objects.create(makerspace=space, version="v1", body="Guardian terms")
    if request.param:
        GuardianConsent.objects.create(
            makerspace=space, profile=minor, terms=terms, terms_version=terms.version,
            method=GuardianConsent.Method.GUARDIAN_ACCOUNT, guardian_user=published.user,
            signed_name="Guardian", signed_at=now, valid_until=now + timedelta(days=30),
        )
    return profile, request.param


def _project(title, *, owner=None, teammates=()):
    return {"title": title, "subtitle": "", "description": "", "tags": [], "image_url": None,
            "links": [], "status": "in_progress", "started_on": None, "finished_on": None,
            "gallery": [], "owner": owner, "teammates": list(teammates)}


ADULT = {"display_name": "A Maker", "handle": "public.maker", "avatar_url": None}


def _page(projects):
    return {"count": len(projects), "next": None, "previous": None, "results": projects}


def test_minor_public_card_is_minimal_with_or_without_guardian_consent(anonymous, minor_profile):
    profile, _ = minor_profile
    user = profile.user
    user.display_name = user.first_name = user.last_name = ""
    user.save(update_fields=["display_name", "first_name", "last_name"])
    AccountProject.objects.create(profile=profile, title="Junior telescope", public_visible=True)

    response = anonymous.get(f"{PUBLIC_PROFILE}junior.maker/")

    assert response.status_code == 200
    assert response.json() == {"display_name": "junior.maker", "avatar_url": None}
    for private_value in (user.username.encode("utf-8"), b'"username"', b'"first_name"', b'"last_name"'):
        assert response.content.count(private_value) == 0


@pytest.mark.parametrize("access_status", [User.AccessStatus.RESTRICTED, User.AccessStatus.SUSPENDED])
def test_nonactive_access_public_card_is_minimal(anonymous, published, access_status):
    user = published.user
    user.access_status = access_status
    user.save(update_fields=["access_status"])
    AccountProject.objects.create(profile=published, title="Adult telescope", public_visible=True)

    response = anonymous.get(f"{PUBLIC_PROFILE}public.maker/")

    assert response.status_code == 200
    assert response.json() == {"display_name": "A Maker", "avatar_url": None}


def test_minor_projects_subroute_requires_current_guardian_consent(anonymous, minor_profile):
    profile, consented = minor_profile
    AccountProject.objects.create(profile=profile, title="Junior telescope", public_visible=True)

    response = anonymous.get(f"{PUBLIC_PROFILE}junior.maker/projects")

    if consented:
        assert response.status_code == 200
        assert response.json() == _page([_project("Junior telescope")])
    else:
        missing = anonymous.get(f"{PUBLIC_PROFILE}missing.maker/projects")
        assert (missing.status_code, missing.json()["code"]) == (404, "not_found")
        assert (response.status_code, response.json()["code"]) == (404, "not_found")
        assert response.content == missing.content


@pytest.fixture
def minor_owned_project(published, minor_profile):
    profile, consented = minor_profile
    project = AccountProject.objects.create(profile=profile, title="Junior telescope", public_visible=True)
    ProjectTeammate.objects.create(project=project, user=published.user, added_by=profile.user)
    return [_project("Junior telescope", teammates=[ADULT])] if consented else []


def test_adult_public_profile_lists_minor_owned_project_only_with_guardian_consent(anonymous, minor_owned_project):
    response = anonymous.get(f"{PUBLIC_PROFILE}public.maker/")
    assert response.status_code == 200
    assert response.json() == expected_card(projects=minor_owned_project)


def test_adult_public_projects_count_omits_unconsented_minor_owned_project(anonymous, minor_owned_project):
    response = anonymous.get(f"{PUBLIC_PROFILE}public.maker/projects")
    assert response.status_code == 200
    assert response.json() == _page(minor_owned_project)


def test_adult_project_stays_public_with_minor_teammate_card_omitted(anonymous, published, minor_profile):
    profile, _ = minor_profile
    project = AccountProject.objects.create(profile=published, title="Adult telescope", public_visible=True)
    ProjectTeammate.objects.create(project=project, user=profile.user, added_by=published.user)
    expected = [_project("Adult telescope", owner=ADULT)]

    card = anonymous.get(f"{PUBLIC_PROFILE}public.maker/")
    projects = anonymous.get(f"{PUBLIC_PROFILE}public.maker/projects")

    assert card.status_code == 200
    assert card.json() == expected_card(projects=expected)
    assert projects.status_code == 200
    assert projects.json() == _page(expected)


def test_signed_in_co_member_still_reads_minor_projects_without_guardian_consent(anonymous, published, minor_profile):
    profile, _ = minor_profile
    AccountProject.objects.create(profile=profile, title="Junior telescope", public_visible=True)
    anonymous.force_authenticate(published.user)

    response = anonymous.get(f"{PUBLIC_PROFILE}junior.maker/projects")

    assert response.status_code == 200
    assert response.json() == _page([_project("Junior telescope")])
