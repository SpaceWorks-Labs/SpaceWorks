"""A4 project HTTP transitions retain immutable snapshots and receipt replay barriers."""
from uuid import uuid4

import pytest
from django.apps import apps

from tests.events.route_support_cx11a_a4 import audit, event_outsider, exact, off_restore, send
from tests.events.checkin_helpers import make_member
from tests.makerspaces.test_membership_switch_gaps_cx11a import member_client
from tests.modules.test_switch_matrix_objects_ev_support import no_domain_writes
from tests.modules.test_switch_matrix_objects_ev_world import world

pytestmark = [pytest.mark.django_db, pytest.mark.area_events]
M = "events-programme-member-teams-"
A = "events-programme-admin-submissions-"


def submission_world(native):
    space, staff, foreign, rows = world(native)
    config = rows["config"]
    config.team_min, config.team_max = 1, 5
    config.save(update_fields=["team_min", "team_max"])
    application = apps.get_model("events", "HackathonApplication").objects.get(
        event=rows["event"], member=rows["membership"].user)
    application.state, application.registration = "confirmed", rows["registration"]
    application.save(update_fields=["state", "registration"])
    stage = apps.get_model("events", "SubmissionStage").objects.create(event=rows["event"], position=1,
        name="A4 presentation", content_mode="presentation", deadline=rows["event"].ends_at)
    rows["stage"] = stage
    return space, staff, foreign, rows


@pytest.mark.parametrize("native", [False, True])
@pytest.mark.parametrize("key", ["events", "events.hackathons", "membership"])
def test_project_save_submit_amend_triage_withdraw_retains_snapshots_and_receipts(native, key):
    space, staff, foreign, rows = submission_world(native)
    event, project = rows["event"], rows["submission"]
    member = member_client(rows["membership"].user, native)
    peer = member_client(make_member(space, username="a4-project-peer"), native)
    kwargs = {"makerspace_id": space.pk, "pk": event.pk, "team_id": rows["team"].pk}
    admin_kwargs = {"pk": event.pk, "submission_id": project.pk}
    save = {"operation_id": str(uuid4()), "expected_version": project.version,
        "title": "A4 actual project", "ai_declaration": {"used": False, "details": ""},
        "reuse_declaration": {"used": False, "details": ""}}
    exact(send(member, M + "submission", kwargs, save, "patch"))
    project.refresh_from_db()
    assert (project.title, project.version) == ("A4 actual project", save["expected_version"] + 1)
    audit(space, "event.submission_save", project)
    submit = {"operation_id": str(uuid4()), "expected_version": project.version, "stage_id": rows["stage"].pk}
    submitted = exact(send(member, M + "submission-submit", kwargs, submit))
    first = apps.get_model("events", "SubmissionSnapshot").objects.get(pk=submitted["snapshot_id"])
    assert (first.submission_id, first.project["title"]) == (project.pk, "A4 actual project")
    audit(space, "event.submission_submit", project)
    amend = {"operation_id": str(uuid4()), "expected_version": submitted["version"],
             "reason": "Correct project title", "patch": {"title": "A4 corrected project"}}
    amended = exact(send(staff, A + "amend", admin_kwargs, amend))
    assert amended["snapshot_id"] != first.pk
    second = type(first).objects.get(pk=amended["snapshot_id"])
    assert (second.sequence, second.project["title"]) == (first.sequence + 1, "A4 corrected project")
    first.refresh_from_db()
    assert first.project["title"] == "A4 actual project"
    audit(space, "event.submission_amend", project)
    triage = {"operation_id": str(uuid4()), "expected_version": amended["version"],
              "triage": "eligible", "reason": "Staff checked project"}
    triaged = exact(send(staff, A + "triage", admin_kwargs, triage))
    assert triaged["triage"] == "eligible"
    project.refresh_from_db()
    assert project.triage == "eligible"
    audit(space, "event.submission_triaged", project)
    withdraw = {"operation_id": str(uuid4()), "expected_version": project.version}
    withdrawn = exact(send(member, M + "submission-withdraw", kwargs, withdraw))
    assert withdrawn["state"] == "withdrawn"
    project.refresh_from_db()
    assert (project.state, project.current_snapshot_id) == ("withdrawn", second.pk)
    audit(space, "event.submission_withdraw", project)
    writes = [(member, M + "submission", kwargs, save, "patch"),
              (member, M + "submission-submit", kwargs, submit, "post"),
              (staff, A + "amend", admin_kwargs, amend, "post"),
              (staff, A + "triage", admin_kwargs, triage, "post"),
              (member, M + "submission-withdraw", kwargs, withdraw, "post")]
    def outsiders():
        for _, name, args, body, method in writes:
            if name.startswith(A):
                event_outsider(foreign, native, name, args, body, method)
            else:
                # 481/494/520: a same-space person outside this roster gets no object standing.
                with no_domain_writes():
                    exact(send(peer, name, args, body, method), 404, "not_found")
    def restored():
        for client, name, args, body, method in writes:
            result = exact(send(client, name, args, body, method))
            assert result["id"] == project.pk
        data = exact(send(member, M + "submission", kwargs, method="get"))
        assert (data["id"], data["state"], data["snapshot_id"]) == (project.pk, "withdrawn", second.pk)
        assert type(first).objects.filter(submission=project).count() == 3  # original seed plus two HTTP snapshots
    exact(send(member, M + "submission", kwargs, method="get"))
    probes = [(lambda fresh, c=c, n=n, a=a, b=b, m=m: send(c, n, a, b, m,
        fresh=fresh if key != "membership" or c is member else False),
        (403, "membership_required") if key == "membership" and c is member else
        (200, None) if key == "membership" else (404, "not_found")) for c, n, a, b, m in writes]
    # A staff replay is a stable reference even with membership off; a fresh
    # admin command would still be a domain write and is outside this refusal probe.
    probes.append((lambda fresh: send(member, M + "submission", kwargs, method="get"),
                   (200, None) if key == "membership" else (404, "not_found")))
    off_restore(space, key, probes,
        outsider=outsiders, restored=restored)
