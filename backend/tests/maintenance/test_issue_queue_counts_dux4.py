"""DEEP-UX-4: the staff repairs queue counts every state under the other filters."""

import pytest

from apps.maintenance.models import IssueReport
from apps.maintenance.repairs import services_issues as svc
from tests.maintenance.l16_helpers import world
from tests.return_helpers import authenticated_client

pytestmark = pytest.mark.django_db


def listing(user, w, query=""):
    response = authenticated_client(user).get(f"/api/v1/admin/makerspaces/{w.space.pk}/issues?{query}")
    assert response.status_code == 200, response.content
    return response.json()


def test_state_counts_ignore_the_state_filter_but_follow_area():
    w = world("dux4-rq")
    machine_issue = svc.open_issue(w.manager, w.space, subject_type="machine", subject=w.machine, title="Lens")
    svc.open_issue(w.manager, w.space, subject_type="bookable_space", subject=w.room, title="Leak")
    IssueReport.objects.filter(pk=machine_issue.pk).update(state=IssueReport.State.FIXED)

    body = listing(w.manager, w, "state=fixed,closed,rejected")
    assert [row["id"] for row in body["results"]] == [machine_issue.pk]
    counts = body["state_counts"]
    assert set(counts) == set(IssueReport.State.values)
    assert counts["fixed"] == 1 and sum(counts.values()) == 2

    rooms = listing(w.manager, w, "area=rooms")["state_counts"]
    assert rooms["fixed"] == 0 and sum(rooms.values()) == 1


def test_counts_never_include_issues_outside_the_actor_scope():
    from apps.machines.models_membership_scope import MembershipMachineTypeScope
    from apps.makerspaces.models import MakerspaceMembership
    from tests.return_helpers import make_member

    w = world("dux4-rq-scope")
    scoped = make_member("dux4-rq-scope-mm", w.space, membership_role="machine_manager")
    membership = MakerspaceMembership.staff_tracks.get(user=scoped, makerspace=w.space)
    MembershipMachineTypeScope.objects.create(membership=membership, machine_type=w.other_kind)
    svc.open_issue(w.manager, w.space, subject_type="machine", subject=w.machine, title="Out of scope")
    svc.open_issue(w.manager, w.space, subject_type="machine", subject=w.other, title="In scope")
    body = listing(scoped, w)
    assert [row["title"] for row in body["results"]] == ["In scope"]
    assert sum(body["state_counts"].values()) == 1
