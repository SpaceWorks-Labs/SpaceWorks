"""Phase 12 -- maker profiles, and the three registrations that fail silently if missed.

The feature is easy; the invariants around it are not. A public image that no collector
knows about outlives every row that could name it, a purge that forgets the profile
leaves community content behind after the module was destroyed, and a directory that
lists everyone publishes people who never agreed to be published.
"""

import pytest
from rest_framework.exceptions import ValidationError
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.inventory.public_image_storage import (
    build_object_key,
    public_image_key_in_use,
)
from apps.makerspaces import profile_projects, profile_services
from apps.makerspaces.account_profile import account_profile_for
from apps.makerspaces.models import (
    AccountProfile,
    AccountProject,
    Makerspace,
    MakerspaceMembership,
    MakerspaceRole,
)

pytestmark = pytest.mark.django_db


def make_space(slug="profile-space"):
    return Makerspace.objects.create(name=slug, slug=slug)


def member(makerspace, username="profile-member", display_name="Ada Lovelace"):
    user = User.objects.create_user(
        username=f"{username}-{makerspace.slug}",
        email=f"{username}-{makerspace.slug}@example.test",
        display_name=display_name,
        access_status=User.AccessStatus.ACTIVE,
    )
    return MakerspaceMembership.objects.create(
        user=user, makerspace=makerspace, role=MakerspaceMembership.Role.CUSTOM,
        assigned_role=MakerspaceRole.objects.get(makerspace=makerspace, slug="member"),
        status="active",
    )


def authed(user):
    client = APIClient()
    client.force_authenticate(user=user)
    return client


def profile_url(makerspace):
    return f"/api/v1/member/makerspaces/{makerspace.id}/profile"


def directory_url(makerspace):
    return f"/api/v1/member/makerspaces/{makerspace.id}/directory"


# --- the surface ------------------------------------------------------------------


def test_a_member_writes_their_own_profile_and_reads_it_back():
    space = make_space()
    membership = member(space)

    response = authed(membership.user).put(
        profile_url(space),
        {
            "is_visible": True,
            "headline": "Embedded systems",
            "institution": "Some College",
            "bio": "I build small robots.",
            "interests": ["robotics", "cnc"],
            "languages": ["Malayalam", "English"],
            "education": [{"institution": "Some College", "qualification": "BTech", "year": "2024"}],
            "projects": [
                {
                    "title": "Line follower",
                    "description": "A small robot.",
                    "links": [{"label": "Repo", "url": "https://example.test/repo"}],
                }
            ],
        },
        format="json",
    )
    assert response.status_code == 200, response.data
    assert response.data["display_name"] == "Ada Lovelace"
    assert response.data["interests"] == ["robotics", "cnc"]
    assert len(response.data["projects"]) == 1
    assert response.data["projects"][0]["title"] == "Line follower"


def test_a_javascript_link_is_refused():
    """These render as an href on a page other members read."""
    space = make_space()
    membership = member(space)

    response = authed(membership.user).put(
        profile_url(space),
        {"projects": [{"title": "X", "links": [{"label": "Go", "url": "javascript:alert(1)"}]}]},
        format="json",
    )
    assert response.status_code == 400


def test_lists_are_capped():
    space = make_space()
    membership = member(space)

    response = authed(membership.user).put(
        profile_url(space),
        {"interests": [f"tag-{index}" for index in range(50)]},
        format="json",
    )
    assert response.status_code == 400


def test_saving_projects_replaces_the_list_and_rejects_a_foreign_id():
    space = make_space()
    membership = member(space)
    client = authed(membership.user)
    client.put(
        profile_url(space),
        {"projects": [{"title": "First"}, {"title": "Second"}]},
        format="json",
    )
    kept = AccountProject.objects.get(title="First")

    # Sending only one back deletes the other: with a merge there is no way to express
    # removing a project at all.
    response = client.put(
        profile_url(space), {"projects": [{"id": kept.pk, "title": "First renamed"}]},
        format="json",
    )
    assert response.status_code == 200
    assert list(AccountProject.objects.values_list("title", flat=True)) == ["First renamed"]

    # A foreign id is a 400, never a silent drop.
    other = member(make_space("other-space"), username="other-member")
    foreign = AccountProject.objects.create(
        profile=account_profile_for(other.user), title="Theirs"
    )
    response = client.put(
        profile_url(space), {"projects": [{"id": foreign.pk, "title": "Stolen"}]},
        format="json",
    )
    assert response.status_code == 400
    foreign.refresh_from_db()
    assert foreign.title == "Theirs"


def test_changing_the_github_handle_drops_the_cached_count():
    """Otherwise one account's total shows under another account's name."""
    space = make_space()
    membership = member(space)
    profile = account_profile_for(membership.user)
    AccountProfile.objects.filter(pk=profile.pk).update(
        github_username="first", github_contributions=1234
    )

    authed(membership.user).put(
        profile_url(space), {"github_username": "second"}, format="json"
    )
    profile.refresh_from_db()
    assert profile.github_username == "second"
    assert profile.github_contributions is None


# --- privacy ----------------------------------------------------------------------


def test_the_directory_lists_visible_members_and_counts_the_hidden():
    space = make_space()
    shown = member(space, username="shown", display_name="Shown Person")
    hidden = member(space, username="hidden", display_name="Hidden Person")
    viewer = member(space, username="viewer", display_name="Viewer")
    profile_services.save_profile(shown, {"headline": "Welder"})
    # CX13 retired the writable switch. The directory still honours stored hidden profiles.
    profile = account_profile_for(hidden.user)
    AccountProfile.objects.filter(pk=profile.pk).update(is_visible=False)

    response = authed(viewer.user).get(directory_url(space))
    assert response.status_code == 200
    listed = response.data["members"]
    # Open by default (decision 303): everyone who has not hidden their profile is listed.
    assert [row["display_name"] for row in listed] == ["Shown Person", "Viewer"]
    # Only the member who hid their profile counts as hidden; they are not named.
    assert response.data["hidden_count"] == 1


def test_a_directory_row_never_carries_contact_details():
    space = make_space()
    shown = member(space, username="shown", display_name="Shown Person")
    viewer = member(space, username="viewer")
    profile_services.save_profile(shown, {"is_visible": True})

    row = authed(viewer.user).get(directory_url(space)).data["members"][0]
    assert set(row) == {"membership_id", "display_name", "headline", "avatar_url"}


def test_an_unpublished_profile_is_a_404_to_another_member():
    space = make_space()
    hidden = member(space, username="hidden")
    viewer = member(space, username="viewer")
    foreign = member(make_space("profile-foreign"), username="foreign")
    profile_services.save_profile(hidden, {"bio": "private"})
    AccountProfile.objects.filter(user=hidden.user).update(is_visible=False)

    client = authed(viewer.user)
    url = directory_url(space)
    hidden_response = client.get(f"{url}/{hidden.pk}")
    foreign_response = client.get(f"{url}/{foreign.pk}")
    missing = client.get(f"{url}/0")

    assert (hidden_response.status_code, hidden_response.data["code"]) == (404, "not_found")
    assert (hidden_response.status_code, hidden_response.data) == (missing.status_code, missing.data)
    assert (foreign_response.status_code, foreign_response.data) == (missing.status_code, missing.data)


def test_a_non_member_reaches_nothing():
    space = make_space()
    member(space)
    outsider = User.objects.create_user(
        username="outsider", email="outsider@example.test",
        access_status=User.AccessStatus.ACTIVE,
    )

    assert authed(outsider).get(profile_url(space)).status_code == 403
    assert authed(outsider).get(directory_url(space)).status_code == 403


def test_the_directory_needs_the_membership_module():
    from apps.makerspaces.module_install import uninstall_module
    from tests.module_helpers import disable_module

    space = make_space()
    viewer = member(space, username="viewer")
    disable_module(space, "membership")

    # The typed `module` 400 every other module gate raises, not a permission error:
    # the caller is allowed here, the space just does not run the module.
    response = authed(viewer.user).get(directory_url(space))
    assert response.status_code == 404
    assert "module" in response.data


def test_save_projects_rejects_a_foreign_id_before_writing_anything():
    space = make_space()
    membership = member(space)
    profile = profile_services.profile_for(membership)

    with pytest.raises(ValidationError):
        profile_projects.save_projects(profile, [{"title": "New"}, {"id": 999, "title": "X"}])


def test_an_account_level_key_is_seen_by_the_collision_check_and_survives_a_space_purge():
    """Decision 305: migrated keys are SHARED with the legacy row, so the space purge must not delete them."""
    from apps.makerspaces.account_profile_purge import without_account_held

    space = make_space()
    membership = member(space)
    account = account_profile_for(membership.user)
    key = build_object_key("member", space.id, ".png")
    AccountProfile.objects.filter(pk=account.pk).update(avatar_key=key)
    project_key = build_object_key("member", space.id, ".jpg")
    project = AccountProject.objects.create(profile=account, title="P", image_key=project_key)

    assert public_image_key_in_use(space.id, key) is True
    assert public_image_key_in_use(space.id, key, account_profile_id=account.pk) is False
    assert public_image_key_in_use(space.id, project_key, account_project_id=project.pk) is False
    assert without_account_held([key, project_key, "member/1/other.png"]) == ["member/1/other.png"]
