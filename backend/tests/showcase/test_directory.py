"""Space skills directory and projects gallery: visibility, scope and staff hide (decisions 978-982)."""
import pytest

from apps.audit.models import AuditLog
from apps.makerspaces.account_profile import account_profile_for
from apps.makerspaces.models import AccountProfile, AccountProject
from apps.makerspaces.models_showcase import ProjectTeammate, ShowcaseHide

from .conftest import client_for, make_person

pytestmark = pytest.mark.django_db


def skills(user, *rows, **toggles):
    account_profile_for(user)
    AccountProfile.objects.filter(user=user).update(
        skills=[{"name": name, "level": level} for name, level in rows], **toggles)


def directory(space, user, **params):
    return client_for(user).get(f"/api/v1/member/makerspaces/{space.pk}/skills", params)


def names(response):
    return [row["display_name"] for row in response.data["results"]]


def test_directory_lists_self_declared_skills_of_visible_members(space_a, ada, grace):
    skills(ada, ("3D printing", 3), ("Woodworking", 1))
    skills(grace, ("3d  printing", 2))
    response = directory(space_a, grace)
    assert response.status_code == 200 and names(response) == ["Ada", "Grace"]
    facet = {f["key"]: f for f in response.data["facets"]}["3d printing"]
    assert (facet["members"], facet["can_teach"]) == (2, 1)
    assert names(directory(space_a, grace, skill="3d printing", level=3)) == ["Ada"]
    assert names(directory(space_a, grace, q="wood")) == ["Ada"]
    assert directory(space_a, grace, level=9).status_code == 400


def test_directory_respects_profile_switches_and_membership(space_a, space_b, ada, grace, stranger):
    skills(ada, ("Soldering", 3), show_skills=False)
    skills(grace, ("Soldering", 2), is_visible=False)
    skills(stranger, ("Soldering", 3))
    assert names(directory(space_a, ada)) == []
    # Only this space's active members: stranger (space-b only) never lists in space-a.
    skills(ada, ("Soldering", 3), show_skills=True)
    assert names(directory(space_a, ada)) == ["Ada"]
    # A member of another space is refused, and so is a logged-out caller.
    assert directory(space_a, stranger).status_code == 403
    assert client_for().get(f"/api/v1/member/makerspaces/{space_a.pk}/skills").status_code == 401


def test_malformed_skill_rows_are_ignored(space_a, ada):
    account_profile_for(ada)
    AccountProfile.objects.filter(user=ada).update(skills=["x", {"name": "", "level": 2}, {"name": "ok", "level": 7},
                                                           {"name": "Fine", "level": 2}])
    assert directory(space_a, ada).data["results"][0]["skills"] == [{"name": "Fine", "level": 2, "key": "fine"}]


def test_suggestions_are_what_others_here_use(space_a, space_b, ada, grace, stranger):
    skills(ada, ("Laser cutting", 3), ("Electronics", 2))
    skills(grace, ("Laser cutting", 1))
    skills(stranger, ("Welding", 3))
    response = client_for(grace).get(f"/api/v1/member/makerspaces/{space_a.pk}/skills/suggestions", {"q": "las"})
    assert response.data["results"] == ["Laser cutting"]
    everything = client_for(grace).get(f"/api/v1/member/makerspaces/{space_a.pk}/skills/suggestions").data["results"]
    assert everything[0] == "Laser cutting" and "Welding" not in everything


def test_showcase_switch_off_is_404(space_a, ada, grace):
    skills(ada, ("Laser", 3))
    assert directory(space_a, grace).status_code == 200  # on by default
    space_a.enabled_features = [k for k in space_a.enabled_features if k != "membership.showcase"]
    space_a.save(update_fields=["enabled_features"])
    assert directory(space_a, grace).status_code == 404
    assert client_for(grace).get(f"/api/v1/member/makerspaces/{space_a.pk}/projects").status_code == 404
    # The member's own profile is not behind the switch.
    assert client_for(ada).get("/api/v1/member/profile").status_code == 200


def project(user, title, published=True, **fields):
    row = AccountProject.objects.create(profile=account_profile_for(user), title=title, public_visible=published,
                                        **fields)
    return row


def gallery(space, user, **params):
    return client_for(user).get(f"/api/v1/member/makerspaces/{space.pk}/projects", params)


def test_gallery_shows_published_projects_of_this_spaces_members(space_a, ada, grace, stranger):
    project(ada, "Robot")
    project(ada, "Secret draft", published=False)
    project(stranger, "Elsewhere")
    response = gallery(space_a, grace)
    assert [p["title"] for p in response.data["results"]] == ["Robot"]
    assert response.data["results"][0]["owner"]["display_name"] == "Ada"
    assert gallery(space_a, stranger).status_code == 403


def test_gallery_excludes_a_nonmember_owners_project_before_filtering(space_a, ada, grace, stranger):
    account_profile_for(grace)
    mine = project(stranger, "Joint build", tags=["cnc"], status="completed")
    ProjectTeammate.objects.create(project=mine, user=grace)  # grace is in space-a, the owner is not
    project(ada, "Lamp", tags=["wood"], status="completed")
    response = gallery(space_a, grace)
    assert response.status_code == 200
    assert response.data["count"] == 1
    assert [p["title"] for p in response.data["results"]] == ["Lamp"]
    filtered = gallery(space_a, grace, tag="cnc")
    assert filtered.status_code == 200
    assert (filtered.data["count"], filtered.data["results"]) == (0, [])
    assert [p["title"] for p in gallery(space_a, grace, tag="wood").data["results"]] == ["Lamp"]
    assert [p["title"] for p in gallery(space_a, grace, status="completed").data["results"]] == ["Lamp"]
    assert [p["title"] for p in gallery(space_a, grace, q="lam").data["results"]] == ["Lamp"]
    invalid = gallery(space_a, grace, status="bogus")
    assert invalid.status_code == 400
    assert "status" in invalid.data
    assert invalid.data["status"].code == "invalid"


def test_gallery_honours_the_owners_projects_switch(space_a, ada, grace):
    project(ada, "Robot")
    AccountProfile.objects.filter(user=ada).update(show_projects=False)
    assert gallery(space_a, grace).data["results"] == []
    AccountProfile.objects.filter(user=ada).update(show_projects=True, is_visible=False)
    assert gallery(space_a, grace).data["results"] == []


def test_staff_can_hide_and_restore_a_skill_audited(space_a, ada, grace, manager):
    skills(ada, ("Rude entry", 3), ("Laser", 2))
    membership = ada.makerspace_memberships.get(makerspace=space_a)
    staff = client_for(manager)
    base = f"/api/v1/admin/makerspaces/{space_a.pk}/showcase"
    response = staff.post(f"{base}/hides", {"kind": "skill", "membership_id": membership.pk,
                                            "skill_key": "Rude Entry", "reason": "abusive"}, format="json")
    assert response.status_code == 201 and response.data["skill_key"] == "rude entry"
    assert [s["name"] for s in directory(space_a, grace).data["results"][0]["skills"]] == ["Laser"]
    listing = staff.get(f"{base}/skills")
    assert {s["name"]: s["hidden"] for s in listing.data["results"][0]["skills"]} == {"Rude entry": True, "Laser": False}
    assert AuditLog.objects.get(action="showcase.skill_hidden").makerspace_id == space_a.pk
    assert staff.delete(f"{base}/hides/{response.data['id']}").status_code == 204
    assert len(directory(space_a, grace).data["results"][0]["skills"]) == 2
    assert AuditLog.objects.filter(action="showcase.skill_restored").count() == 1
    # The member's own profile is untouched: a hide never edits the account row.
    assert len(AccountProfile.objects.get(user=ada).skills) == 2


def test_staff_can_hide_a_project_only_from_this_space(space_a, space_b, ada, grace, stranger, manager):
    row = project(ada, "Abusive")
    base = f"/api/v1/admin/makerspaces/{space_a.pk}/showcase"
    staff = client_for(manager)
    assert staff.post(f"{base}/hides", {"kind": "project", "project_id": row.pk}, format="json").status_code == 201
    assert gallery(space_a, grace).data["results"] == []
    assert [p["hidden"] for p in staff.get(f"{base}/projects").data["results"]] == [True]
    assert AccountProject.objects.get(pk=row.pk).public_visible is True
    # Space-b is untouched (ada is also a member there).
    assert [p["title"] for p in gallery(space_b, stranger).data["results"]] == ["Abusive"]


def test_hide_refusals(space_a, space_b, ada, grace, stranger, manager):
    skills(ada, ("Laser", 2))
    membership = ada.makerspace_memberships.get(makerspace=space_a)
    body = {"kind": "skill", "membership_id": membership.pk, "skill_key": "laser"}
    base = f"/api/v1/admin/makerspaces/{space_a.pk}/showcase/hides"
    # A plain member is not staff; a manager of another space cannot reach this one.
    assert client_for(grace).post(base, body, format="json").status_code in (401, 403, 404)
    from tests.return_helpers import make_member
    other_manager = make_member("showcase-manager-b", space_b)
    assert client_for(other_manager).post(base, body, format="json").status_code in (403, 404)
    staff = client_for(manager)
    # Not a skill the member declared, not a project in this space, malformed bodies.
    assert staff.post(base, {**body, "skill_key": "welding"}, format="json").status_code == 404
    assert staff.post(base, {"kind": "project", "project_id": 99999999}, format="json").status_code == 404
    assert staff.post(base, {"kind": "skill"}, format="json").status_code == 400
    assert ShowcaseHide.objects.count() == 0


def test_hide_is_idempotent(space_a, ada, manager):
    skills(ada, ("Laser", 2))
    membership = ada.makerspace_memberships.get(makerspace=space_a)
    base = f"/api/v1/admin/makerspaces/{space_a.pk}/showcase/hides"
    body = {"kind": "skill", "membership_id": membership.pk, "skill_key": "laser"}
    client = client_for(manager)
    assert client.post(base, body, format="json").status_code == 201
    assert client.post(base, body, format="json").status_code == 201
    assert ShowcaseHide.objects.count() == 1
