import pytest

from apps.audit.models import AuditLog
from apps.makerspaces.models import MakerspaceMembership, MembershipUnit, MemberUnit, StaffUnitScope
from apps.makerspaces.models_showcase import ProjectInvite, ProjectTeammate, ShowcaseHide, TeammateBlock
from apps.makerspaces.showcase_directory import gallery_queryset
from tests.return_helpers import make_member
from tests.showcase.conftest import client_for, make_person, make_space
from tests.showcase.test_directory import gallery, project, skills

pytestmark = pytest.mark.django_db


@pytest.fixture
def showcase(settings):
    settings.INFRA_HOSTS = {*settings.INFRA_HOSTS, "testserver"}
    space = make_space("lim-h1-showcase")
    return space, make_person("ada", space), make_person("grace", space)


def test_owner_lists_and_cancels_pending_teammate_invitation(showcase, monkeypatch):
    from apps.makerspaces import showcase_teammate_consent

    _, ada, grace = showcase
    monkeypatch.setattr(showcase_teammate_consent, "is_minor", lambda user: user.pk == grace.pk)
    monkeypatch.setattr(showcase_teammate_consent, "ADDS_PER_HOUR", 1)
    own = project(ada, "Board", published=False)
    owner = client_for(ada)
    added = owner.post(f"/api/v1/member/projects/{own.pk}/teammates", {"account_id": grace.pk}, format="json")
    assert (added.status_code, added.data.get("code"), added.data["teammates"]) == (200, None, [])
    invite = ProjectInvite.objects.get(project=own, user=grace)
    base = f"/api/v1/member/projects/{own.pk}/invitations"
    other_client = client_for(grace)
    for refused in (other_client.get(base), other_client.delete(f"{base}/{invite.pk}")):
        assert (refused.status_code, refused.data["code"]) == (404, "not_found")
    listed = owner.get(base)
    assert listed.status_code == 200
    assert len(listed.data) == 1
    assert set(listed.data[0]) == {"id", "account_id", "display_name", "created_at"}
    assert (listed.data[0]["id"], listed.data[0]["account_id"], listed.data[0]["display_name"]) == (
        invite.pk, grace.pk, "Grace",
    )

    assert owner.delete(f"{base}/{invite.pk}").status_code == 204
    replay = owner.delete(f"{base}/{invite.pk}")
    refused = other_client.post(f"/api/v1/member/project-notices/invites/{own.pk}")
    assert (replay.status_code, replay.data["code"]) == (404, "not_found")
    assert (refused.status_code, refused.data["code"]) == (404, "not_found")
    assert owner.get(base).data == []
    assert not ProjectTeammate.objects.filter(project=own, user=grace).exists()
    assert not TeammateBlock.objects.filter(owner=ada, person=grace).exists()
    assert AuditLog.objects.get(actor=ada, action="member.project_invite_cancelled").meta["project_id"] == own.pk
    throttled = owner.post(f"/api/v1/member/projects/{own.pk}/teammates", {"account_id": grace.pk}, format="json")
    assert (throttled.status_code, throttled.data["code"]) == (429, "throttled")


def test_hide_reason_read_uses_restore_scope_for_skills_and_projects(showcase):
    space_a, ada, grace = showcase
    space_b = make_space("lim-h1-other-showcase")
    space_a.enabled_features = sorted(set(space_a.enabled_features) | {"membership.units", "membership.unit_scoped_staff"})
    space_a.save(update_fields=["enabled_features"])
    unit = MemberUnit.objects.create(makerspace=space_a, name="North", slug="north", code="N", path="/N/")
    staff = make_member("lim-h1-showcase-staff", space_a)
    StaffUnitScope.objects.create(makerspace=space_a, unit=unit,
        membership=MakerspaceMembership.staff_tracks.get(makerspace=space_a, user=staff))
    MembershipUnit.objects.create(makerspace=space_a, unit=unit,
        membership=grace.makerspace_memberships.get(makerspace=space_a))
    client = client_for(staff)
    path = f"/api/v1/admin/makerspaces/{space_a.pk}/showcase/hides"
    for person in (ada, grace):
        skills(person, ("Laser", 2))
    inside = ShowcaseHide.objects.create(makerspace=space_a, kind="skill", skill_key="laser",
        membership=grace.makerspace_memberships.get(makerspace=space_a), reason="Personal information")
    outside = ShowcaseHide.objects.create(makerspace=space_a, kind="project", project_id=project(ada, "Outside").pk,
        reason="Private moderation note")
    foreign = ShowcaseHide.objects.create(makerspace=space_b, kind="project", project_id=project(ada, "Foreign").pk)
    local = project(ada, "Scoped through teammate")
    ProjectTeammate.objects.create(project=local, user=grace)
    inside_project = ShowcaseHide.objects.create(makerspace=space_a, kind="project", project_id=local.pk, reason="Spam")
    before = AuditLog.objects.count()
    for row, reason in ((inside, "Personal information"), (inside_project, "Spam")):
        result = client.get(f"{path}/{row.pk}")
        assert (result.status_code, result.data.get("code"), result.data["reason"]) == (200, None, reason)
    for row in (outside, foreign):
        result = client.get(f"{path}/{row.pk}")
        assert (result.status_code, result.data["code"]) == (404, "not_found")
    assert AuditLog.objects.count() == before


def test_gallery_filters_local_owner_projects_without_eager_teammate_query(showcase, django_assert_num_queries):
    space_a, ada, grace = showcase
    space_b = make_space("lim-h1-other-showcase")
    outside = make_person("lim-h1-outside", space_b)
    local = project(ada, "CNC project", tags=["cnc"])
    foreign = project(outside, "Foreign project", tags=["cnc"])
    ProjectTeammate.objects.create(project=local, user=outside)
    ProjectTeammate.objects.create(project=foreign, user=grace)
    project(ada, "Different tag", tags=["wood"])
    with django_assert_num_queries(0):
        gallery_queryset(space_a)
    response = gallery(space_a, grace, tag="cnc")
    assert (response.status_code, response.data.get("code"), response.data["count"]) == (200, None, 1)
    assert [row["id"] for row in response.data["results"]] == [local.pk]
