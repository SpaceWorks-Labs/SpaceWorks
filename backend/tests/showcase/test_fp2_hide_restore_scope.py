import pytest

from apps.audit.models import AuditLog
from apps.makerspaces.models import MakerspaceMembership, MemberUnit, MembershipUnit, StaffUnitScope
from apps.makerspaces.models_showcase import ProjectTeammate, ShowcaseHide
from tests.return_helpers import authenticated_client, make_member

from .test_directory import project, skills

pytestmark = pytest.mark.django_db


@pytest.fixture
def moderation(space_a, ada, grace):
    space_a.enabled_features = sorted(set(space_a.enabled_features) | {"membership.units", "membership.unit_scoped_staff"})
    space_a.save(update_fields=["enabled_features"])
    north = MemberUnit.objects.create(makerspace=space_a, name="North", slug="north", code="N", path="/N/")
    south = MemberUnit.objects.create(makerspace=space_a, name="South", slug="south", code="S", path="/S/")
    actor = make_member("scoped-showcase-manager", space_a)
    staff_row = MakerspaceMembership.staff_tracks.get(makerspace=space_a, user=actor)
    StaffUnitScope.objects.create(makerspace=space_a, membership=staff_row, unit=north)
    MembershipUnit.objects.create(makerspace=space_a, membership=ada.makerspace_memberships.get(makerspace=space_a), unit=south)
    MembershipUnit.objects.create(makerspace=space_a, membership=grace.makerspace_memberships.get(makerspace=space_a), unit=north)
    return authenticated_client(actor), f"/api/v1/admin/makerspaces/{space_a.pk}/showcase/hides"


@pytest.mark.parametrize("through_teammate", [False, True])
def test_scoped_project_restore_requires_owner_or_teammate_in_scope(space_a, ada, grace, manager, moderation, through_teammate):
    client, url = moderation
    outside = project(ada, "Outside unit")
    inside = project(ada if through_teammate else grace, "Inside unit")
    if through_teammate:
        ProjectTeammate.objects.create(project=inside, user=grace)
    outside_hide = ShowcaseHide.objects.create(makerspace=space_a, kind="project", project_id=outside.pk, hidden_by=manager)
    inside_hide = ShowcaseHide.objects.create(makerspace=space_a, kind="project", project_id=inside.pk, hidden_by=manager)
    audits = AuditLog.objects.filter(makerspace=space_a, action="showcase.project_restored")

    hide = client.post(url, {"kind": "project", "project_id": outside.pk}, format="json")
    refusal = client.delete(f"{url}/{outside_hide.pk}")
    assert (hide.status_code, hide.data["code"]) == (404, "not_found")
    assert (refusal.status_code, refusal.data["code"]) == (404, "not_found")
    assert ShowcaseHide.objects.filter(pk=outside_hide.pk).exists()
    assert not audits.exists()

    restored = client.delete(f"{url}/{inside_hide.pk}")
    assert restored.status_code == 204
    assert not ShowcaseHide.objects.filter(pk=inside_hide.pk).exists()
    assert audits.get().meta["project_id"] == inside.pk


def test_scoped_skill_restore_keeps_the_existing_scope_rule(space_a, ada, grace, manager, moderation):
    client, url = moderation
    for user in (ada, grace):
        skills(user, ("Laser", 2))
    outside, inside = [ShowcaseHide.objects.create(
        makerspace=space_a, kind="skill", membership=user.makerspace_memberships.get(makerspace=space_a),
        skill_key="laser", hidden_by=manager,
    ) for user in (ada, grace)]
    audits = AuditLog.objects.filter(makerspace=space_a, action="showcase.skill_restored")

    refusal = client.delete(f"{url}/{outside.pk}")
    assert (refusal.status_code, refusal.data["code"]) == (404, "not_found")
    assert ShowcaseHide.objects.filter(pk=outside.pk).exists()
    assert not audits.exists()

    assert client.delete(f"{url}/{inside.pk}").status_code == 204
    assert not ShowcaseHide.objects.filter(pk=inside.pk).exists()
    assert audits.get().meta["membership_id"] == inside.membership_id
