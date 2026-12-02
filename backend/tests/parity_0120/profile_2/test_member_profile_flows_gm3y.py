"""GAP-MEMBER3C (1150, 1169): the global profile write and the per-space project-import alias, with exact statuses.

PATCH and PUT are one handler, so a refused write must leave the profile and the audit log exactly as they were, and the
per-space alias must import the caller's OWN real submission once, the same as the account-level route.
"""
import pytest

from apps.accounts.models import User
from apps.audit.models import AuditLog
from apps.makerspaces.models import AccountProject, MakerspaceMembership, MakerspaceRole
from apps.makerspaces.models_account_profile import AccountProfile
from tests.hackmoney_local.helpers import world  # noqa: F401  (fixture re-export)

from .conftest import client_for, make_person
from .test_real_results import own_submission

pytestmark = pytest.mark.django_db
URL = "/api/v1/member/profile"


def _updates():
    return AuditLog.objects.filter(action="member.profile_updated").count()


def test_patch_changes_only_the_named_fields_and_each_write_is_one_audit_row_with_keys_only():
    owner = make_person("gm3y-profile-owner")
    client = client_for(owner)
    first = client.patch(URL, {"headline": "Maker of things"}, format="json")
    assert first.status_code == 200 and first.data["headline"] == "Maker of things"
    second = client.patch(URL, {"bio": "I weld."}, format="json")
    assert second.status_code == 200 and (second.data["headline"], second.data["bio"]) == ("Maker of things", "I weld.")
    assert _updates() == 2
    entries = list(AuditLog.objects.filter(action="member.profile_updated").order_by("pk"))
    assert [e.meta["fields"] for e in entries] == [["headline"], ["bio"]]
    assert "Maker of things" not in repr([e.meta for e in entries]) and "I weld." not in repr([e.meta for e in entries])


def test_a_refused_put_or_patch_leaves_the_profile_and_the_audit_log_untouched():
    owner = make_person("gm3y-profile-refused")
    client = client_for(owner)
    assert client.put(URL, {"headline": "Kept", "links": [{"kind": "site", "url": "https://example.test"}]},
                      format="json").status_code == 200
    before = AccountProfile.objects.values().get(user=owner), _updates()
    for verb in (client.put, client.patch):
        scheme = verb(URL, {"headline": "Changed", "links": [{"kind": "x", "url": "javascript:alert(1)"}]}, format="json")
        too_many = verb(URL, {"links": [{"kind": str(i), "url": f"https://e{i}.test"} for i in range(11)]}, format="json")
        assert (scheme.status_code, too_many.status_code) == (400, 400)
        assert "links" in str(scheme.data) and "links" in str(too_many.data)
    assert (AccountProfile.objects.values().get(user=owner), _updates()) == before


def test_a_platform_account_is_refused_the_exact_403_and_no_profile_is_created():
    root = User.objects.create_user(username="gm3y-profile-root", account_kind="platform", role=User.Role.SUPERADMIN,
                                    is_superuser=True, is_staff=True, access_status=User.AccessStatus.ACTIVE)
    client = client_for(root)
    for verb in (client.put, client.patch):
        response = verb(URL, {"headline": "x"}, format="json")
        assert (response.status_code, response.data["code"]) == (403, "member_account_required")
    assert not AccountProfile.objects.filter(user=root).exists() and _updates() == 0
    assert client_for().patch(URL, {"headline": "x"}, format="json").status_code == 401


def test_the_per_space_import_alias_copies_the_callers_own_submission_once_and_refuses_everyone_else(world):  # noqa: F811
    submission, leader = own_submission(world)
    space = world.space
    space.enabled_modules = sorted(set(space.enabled_modules or []) | {"membership"})
    space.save(update_fields=["enabled_modules"])
    MakerspaceMembership.objects.get_or_create(user=leader, makerspace=space, defaults={
        "role": MakerspaceMembership.Role.CUSTOM, "status": "active",
        "assigned_role": MakerspaceRole.objects.get(makerspace=space, slug="member")})
    url = f"/api/v1/member/makerspaces/{space.pk}/profile/project-import"
    outsider = make_person("gm3y-import-outsider")
    refused = client_for(outsider).post(url, {"submission_id": submission.pk}, format="json")
    assert (refused.status_code, refused.data["code"]) == (403, "membership_required")
    assert not AccountProject.objects.filter(source_submission_id=submission.pk).exists()
    member = make_person("gm3y-import-member", space)
    foreign = client_for(member).post(url, {"submission_id": submission.pk}, format="json")
    missing = client_for(member).post(url, {"submission_id": 10**9}, format="json")
    assert (foreign.status_code, foreign.data) == (missing.status_code, missing.data) and foreign.status_code == 404
    created = client_for(leader).post(url, {"submission_id": submission.pk}, format="json")
    assert created.status_code == 201, created.data
    project = AccountProject.objects.get(pk=created.data["id"])
    assert project.source_submission_id == submission.pk and project.profile.user_id == leader.pk
    assert AuditLog.objects.filter(action="member.profile_project_imported", makerspace=space).count() == 1
    again = client_for(leader).post(url, {"submission_id": submission.pk}, format="json")
    assert (again.status_code, again.data["code"]) == (409, "already_imported")
    assert AccountProject.objects.filter(source_submission_id=submission.pk).count() == 1
