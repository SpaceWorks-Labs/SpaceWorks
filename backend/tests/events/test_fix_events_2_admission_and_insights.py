"""FIX-EVENTS-2 (decision 1078): the panel reviewer's workspace publishes its private-read admission, and an
organisation governor with no staff role reaches the organisation insights surface (decision 1067(3) shape)."""
import pytest
from django.apps import apps
from django.utils import timezone

from tests.events.checkin_helpers import make_member
from tests.events.route_support_cx11a_a4 import exact, send
from tests.organizations.test_org_authority import make_user
from tests.modules.switch_matrix_object_helpers import client_for
from tests.modules.test_switch_matrix_objects_ev_world import world

pytestmark = [pytest.mark.django_db, pytest.mark.area_events]
P = "events-programme-admin-"


def _panel(rows, reviewer):
    event, stage = rows["event"], rows["admission_stage"]
    type(stage).objects.filter(pk=stage.pk).update(
        state="open", opens_at=None, closes_at=None, criteria=[{"key": "quality", "label": "Quality"}])
    apps.get_model("events", "AdmissionStageReviewer").objects.create(stage=stage, reviewer=reviewer, added_by=reviewer)
    app = apps.get_model("events", "HackathonApplication").objects.get(event=event, member=rows["membership"].user)
    assignment = apps.get_model("events", "AdmissionStageAssignment").objects.create(
        stage=stage, application=app, reviewer=reviewer, plan_fingerprint="a" * 64)
    return stage, assignment


@pytest.mark.parametrize("native", [False, True])
def test_panel_reviewer_reads_and_submits_without_a_500(native):
    space, client, _foreign, rows = world(native)
    stage, assignment = _panel(rows, rows["role"].member)
    args = {"pk": rows["event"].pk, "stage_id": stage.pk}
    data = exact(send(client, P + "application-stage-my-reviews", args, method="get"))
    assert [(a["id"], a["state"]) for a in data["assignments"]] == [(assignment.pk, "assigned")]
    result = exact(send(client, P + "application-stage-review-submit", {**args, "assignment_id": assignment.pk},
                        {"scores": {"quality": 4}}))
    assert (result["id"], result["state"], result["scores"]) == (assignment.pk, "submitted", {"quality": 4})


def test_non_reviewer_is_refused_with_no_data_and_no_500():
    space, _client, _foreign, rows = world(False)
    stage, assignment = _panel(rows, rows["role"].member)
    outsider = client_for(make_member(space, username="fix-events-2-nonpanel"), space, False)
    args = {"pk": rows["event"].pk, "stage_id": stage.pk}
    listed = send(outsider, P + "application-stage-my-reviews", args, method="get")
    assert listed.status_code in (403, 404), listed.content
    assert b"answers" not in listed.content
    posted = send(outsider, P + "application-stage-review-submit", {**args, "assignment_id": assignment.pk},
                  {"scores": {"quality": 4}})
    assert posted.status_code in (403, 404), posted.content
    assert not apps.get_model("events", "AdmissionStageReview").objects.exists()


def _governed_org(rows):
    event, org = rows["event"], rows["programme"].organization
    apps.get_model("events", "EventOrganizer").objects.create(event=event, organization=org)
    type(event).objects.filter(pk=event.pk).update(starts_at=timezone.now() - timezone.timedelta(days=1))
    return org


@pytest.mark.parametrize("hint", [False, True])
def test_governor_without_a_staff_role_reaches_only_their_organization_insights(hint):
    space, _client, foreign, rows = world(False)
    org = _governed_org(rows)
    from apps.organizations.models import Organization, OrganizationMembership
    governor = make_user("fix-events-2-governor")  # a pure governor: no space membership
    OrganizationMembership.objects.create(organization=org, user=governor,
                                          governance_actions=["manage_organization_profile"])
    name = P + "organization-insights"
    from django.urls import reverse
    url = reverse(name, kwargs={"pk": org.pk}) + (f"?makerspace={space.pk}" if hint else "")  # the matrix sends the hint
    ok = client_for(governor, space, False).get(url)
    assert ok.status_code == 200, ok.content
    # Another organization's governor, a plain member and a seat-less person are all refused.
    other = Organization.objects.create(name="Other", slug="fix-events-2-other")
    other_gov = make_user("fix-events-2-other-gov")
    OrganizationMembership.objects.create(organization=other, user=other_gov,
                                          governance_actions=["manage_organization_profile"])
    plain = make_member(space, username="fix-events-2-plain")
    for user in (other_gov, plain):
        refused = client_for(user, space, False).get(url)
        assert refused.status_code in (403, 404), refused.content
        assert refused.status_code != 200


def test_native_governor_stays_cut():
    space, native, _foreign, rows = world(True)
    org = _governed_org(rows)
    exact(send(native, P + "organization-insights", {"pk": org.pk}, method="get"), 403, "permission_denied")
