"""MEMBER-FINISH-B (1221): member project create and team routes, each addressed by its own URL name.

Create is a member-account act: a person's draft is created and audited, anonymous is 401 and a platform account is 403
`member_account_required` with nothing stored. Someone else's project answers the team routes byte-identically to a
missing one and nothing changes; the home control is the owner, for whom the same calls succeed.
"""
import pytest
from django.urls import reverse

from apps.accounts.models import User
from apps.audit.models import AuditLog
from apps.makerspaces.models import AccountProject
from apps.makerspaces.models_showcase import ProjectTeammate

from .conftest import client_for, make_person

pytestmark = pytest.mark.django_db


def test_a_member_creates_a_draft_project_and_anonymous_and_a_platform_account_are_refused_exactly(ada):
    url = reverse("member-projects")
    created = client_for(ada).post(url, {"title": "Robot arm"}, format="json")
    assert created.status_code == 201 and created.data["title"] == "Robot arm" and created.data["public_visible"] is False
    assert AccountProject.objects.filter(pk=created.data["id"]).count() == 1
    assert "member.project_created" in AuditLog.objects.filter(actor=ada).values_list("action", flat=True)
    anonymous = client_for().post(url, {"title": "Nope"}, format="json")
    assert anonymous.status_code == 401
    root = User.objects.create_user(username="fb-project-root", account_kind="platform", role=User.Role.SUPERADMIN,
                                    is_superuser=True, is_staff=True, access_status=User.AccessStatus.ACTIVE)
    platform = client_for(root).post(url, {"title": "Nope"}, format="json")
    assert (platform.status_code, platform.data["code"]) == (403, "member_account_required")
    assert AccountProject.objects.count() == 1


def test_someone_elses_project_answers_the_team_routes_exactly_like_a_missing_one_and_nothing_changes(ada, grace, stranger):
    project = client_for(ada).post(reverse("member-projects"), {"title": "Robot arm"}, format="json").data
    team = reverse("member-project-teammates", args=[project["id"]])
    absent_team = reverse("member-project-teammates", args=[999999])
    member = reverse("member-project-teammate", args=[project["id"], grace.pk])
    absent_member = reverse("member-project-teammate", args=[999999, grace.pk])
    home = client_for(ada).post(team, {"account_id": grace.pk}, format="json")  # home control: the owner may add a teammate
    assert home.status_code == 200 and ProjectTeammate.objects.count() == 1
    thief = client_for(stranger)
    for url, absent, verb, body in ((team, absent_team, "post", {"account_id": stranger.pk}),
                                    (member, absent_member, "delete", None)):
        foreign = getattr(thief, verb)(url, body, format="json")
        missing = getattr(thief, verb)(absent, body, format="json")
        assert (foreign.status_code, foreign.data) == (missing.status_code, missing.data) and foreign.status_code == 404
    assert ProjectTeammate.objects.count() == 1
    assert AccountProject.objects.get(pk=project["id"]).title == "Robot arm"
    assert client_for(ada).delete(member).status_code == 200 and ProjectTeammate.objects.count() == 0


def test_a_restored_hide_is_gone_so_deleting_it_again_is_the_exact_404_and_a_foreign_hide_is_the_same_404(space_a, ada, manager):
    from apps.makerspaces.account_profile import account_profile_for
    from apps.makerspaces.models import AccountProfile
    from apps.makerspaces.models_showcase import ShowcaseHide
    from tests.return_helpers import make_member, make_space as make_other_space

    account_profile_for(ada)
    AccountProfile.objects.filter(user=ada).update(skills=[{"name": "Laser", "level": 2}])
    membership = ada.makerspace_memberships.get(makerspace=space_a)
    staff = client_for(manager)
    hidden = staff.post(reverse("admin-showcase-hides", args=[space_a.pk]),
                        {"kind": "skill", "membership_id": membership.pk, "skill_key": "laser"}, format="json")
    assert hidden.status_code == 201
    url = reverse("admin-showcase-hide", args=[space_a.pk, hidden.data["id"]])
    foreign = client_for(make_member("fb-showcase-foreign", make_other_space("fb-showcase-other"))).delete(url)
    missing = staff.delete(reverse("admin-showcase-hide", args=[space_a.pk, 999999]))
    assert (foreign.status_code, foreign.data["code"]) == (404, "not_found") and missing.status_code == 404
    assert ShowcaseHide.objects.count() == 1
    assert staff.delete(url).status_code == 204 and ShowcaseHide.objects.count() == 0
    again = staff.delete(url)
    assert (again.status_code, again.data["code"]) == (404, "not_found")
    assert AuditLog.objects.filter(action="showcase.skill_restored").count() == 1
