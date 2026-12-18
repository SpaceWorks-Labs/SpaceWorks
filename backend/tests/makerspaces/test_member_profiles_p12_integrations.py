"""Maker profile image retention and GitHub integration contracts."""

import pytest

from apps.inventory.public_image_storage import build_object_key, public_image_key_in_use
from apps.makerspaces import profile_services
from apps.makerspaces.models import AccountProfile, MakerspaceMembership, MemberProfile, MemberProject
from tests.makerspaces.test_member_profiles_p12 import authed, make_space, member, profile_url

pytestmark = pytest.mark.django_db


def legacy_profile(membership):
    """The pre-0.12 per-membership row: still exists (read-only) and still has its own collectors."""
    return MemberProfile.objects.get_or_create(membership=membership)[0]


# --- the registrations that fail silently -----------------------------------------


def test_the_member_image_kind_is_allowed():
    key = build_object_key("member", 7, ".png")
    assert key.startswith("member/7/")


def test_a_key_claimed_by_one_profile_cannot_be_attached_to_another():
    """Clearing the first would delete the object and blank the second."""
    space = make_space()
    first = legacy_profile(member(space, username="first"))
    second = legacy_profile(member(space, username="second"))
    key = build_object_key("member", space.id, ".png")
    MemberProfile.objects.filter(pk=first.pk).update(avatar_key=key)

    assert public_image_key_in_use(space.id, key, profile_id=second.pk) is True
    # ...but the holder may re-attach its own key without tripping the check.
    assert public_image_key_in_use(space.id, key, profile_id=first.pk) is False


def test_a_project_image_key_is_seen_by_the_collision_check():
    space = make_space()
    profile = legacy_profile(member(space))
    key = build_object_key("member", space.id, ".png")
    project = MemberProject.objects.create(profile=profile, title="P", image_key=key)

    assert public_image_key_in_use(space.id, key) is True
    assert public_image_key_in_use(space.id, key, project_id=project.pk) is False


def test_every_collector_sees_member_imagery():
    """Three collectors, all of which fail OPEN — a miss strands the object silently."""
    from apps.makerspaces.lifecycle import _collect_public_image_keys
    from apps.makerspaces.management.commands.recompute_storage import Command
    from apps.makerspaces.module_purge_collectors import membership_public_image_keys

    space = make_space()
    profile = legacy_profile(member(space))
    avatar = build_object_key("member", space.id, ".png")
    project_key = build_object_key("member", space.id, ".jpg")
    MemberProfile.objects.filter(pk=profile.pk).update(avatar_key=avatar)
    MemberProject.objects.create(profile=profile, title="P", image_key=project_key)

    assert {avatar, project_key} <= set(_collect_public_image_keys(space))
    assert {avatar, project_key} <= set(Command._public_image_keys(space))
    assert {avatar, project_key} <= set(membership_public_image_keys(space))


def test_a_membership_purge_destroys_profiles_but_keeps_the_membership():
    from apps.makerspaces.module_purge_collectors import membership_delete

    space = make_space()
    membership = member(space)
    profile = legacy_profile(membership)
    MemberProject.objects.create(profile=profile, title="P")

    membership_delete(space, None)

    assert not MemberProfile.objects.filter(pk=profile.pk).exists()
    assert not MemberProject.objects.exists(), "projects cascade from the profile"
    # Core RBAC state, deliberately left behind (plan A7).
    assert MakerspaceMembership.objects.filter(pk=membership.pk).exists()


def test_the_membership_plan_declares_its_imagery():
    from apps.makerspaces.module_purge_plans import BY_KEY

    # Without this the purge deletes the rows and leaves the objects unnameable.
    assert BY_KEY["membership"].public_image_keys is not None


# --- GitHub -----------------------------------------------------------------------


def test_github_is_dormant_without_a_token(settings):
    from apps.makerspaces import github_contributions

    settings.GITHUB_API_TOKEN = ""
    space = make_space()
    membership = member(space)
    profile_services.save_profile(membership, {"github_username": "octocat"})
    profile = profile_services.profile_for(membership)

    assert github_contributions.is_configured() is False
    assert github_contributions.due_for_sync(profile) is False
    assert github_contributions.fetch_total("octocat") is None


def test_a_failed_fetch_keeps_the_last_known_count(settings, monkeypatch):
    """A rate-limited GitHub must never blank a profile."""
    from apps.makerspaces import github_contributions

    settings.GITHUB_API_TOKEN = "token"
    space = make_space()
    membership = member(space)
    profile = profile_services.profile_for(membership)
    AccountProfile.objects.filter(pk=profile.pk).update(
        github_username="octocat", github_contributions=987
    )
    profile.refresh_from_db()

    monkeypatch.setattr(github_contributions, "fetch_total", lambda login: None)
    assert github_contributions.refresh(profile) is False

    profile.refresh_from_db()
    assert profile.github_contributions == 987
    # Stamped even on failure, so a broken API backs off instead of being retried on
    # every pass.
    assert profile.github_synced_at is not None
    assert github_contributions.due_for_sync(profile) is False


def test_a_transport_failure_is_swallowed(settings, monkeypatch):
    import urllib.request

    from apps.makerspaces import github_contributions

    settings.GITHUB_API_TOKEN = "token"

    def explode(*args, **kwargs):
        raise OSError("connection reset")

    monkeypatch.setattr(urllib.request, "urlopen", explode)
    assert github_contributions.fetch_total("octocat") is None


def test_profile_reads_never_call_github(settings, monkeypatch):
    """The read path must not depend on an external service being up at all."""
    import urllib.request

    settings.GITHUB_API_TOKEN = "token"
    space = make_space()
    membership = member(space)
    profile_services.save_profile(membership, {"github_username": "octocat"})

    def explode(*args, **kwargs):
        raise AssertionError("a profile read must never reach out to GitHub")

    monkeypatch.setattr(urllib.request, "urlopen", explode)
    assert authed(membership.user).get(profile_url(space)).status_code == 200
