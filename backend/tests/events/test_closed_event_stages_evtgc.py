"""EVT-GAP-C: submission stage, shortlist and reinstate commands on a CLOSED event (cancelled or completed).

Live proofs: `test_submission_stage_switch_commands_cx11a.py`, `test_judging_remaining_routes_cx11a_a2.py`. The
stage and project commands read the stage deadline and the entry state, never `Event.status`, so the same valid
bodies keep their exact audited effect after the event is cancelled or completed (decision 1172).
"""
from datetime import timedelta
from uuid import uuid4

import pytest
from django.apps import apps
from django.utils import timezone

from tests.events.route_helpers_cx11a_a2 import audits, command, model, send, staff_world
from tests.events.test_nested_switch_commands_cx11a import request
from tests.modules.switch_matrix_object_helpers import response_pair
from tests.modules.test_switch_matrix_objects_ev_world import world

pytestmark = [pytest.mark.django_db, pytest.mark.area_events]
CLOSED = ["cancelled", "completed"]


def close(event, status):
    event.status = status
    event.save(update_fields=["status"])


@pytest.mark.parametrize("status", CLOSED)
def test_stage_edit_extension_triage_and_shortlist_apply_on_a_closed_event(status):
    space, client, _foreign, rows = world(False)
    event, actor, project = rows["event"], rows["role"].member, rows["submission"]
    stage = apps.get_model("events", "SubmissionStage").objects.create(event=event, position=1,
        name="EVTGC stage", deadline=event.ends_at - timedelta(minutes=30), shortlist_after=True)
    entry = apps.get_model("events", "SubmissionStageEntry").objects.create(submission=project, stage=stage,
        current_snapshot=rows["snapshot"], submitted_at=timezone.now(), triage="pending")
    apps.get_model("events", "SnapshotStage").objects.create(snapshot=rows["snapshot"], stage=stage)
    final_stage = apps.get_model("events", "SubmissionStage").objects.create(
        event=event, position=2, name="EVTGC final", deadline=event.ends_at, requires_previous=True)
    close(event, status)
    event_kwargs, stage_kwargs = {"pk": event.pk}, {"pk": event.pk, "stage_id": stage.pk}
    current = request(client, "submission-stages", event_kwargs, method="get")
    assert response_pair(current) == (200, None)
    edit = {"operation_id": str(uuid4()), "expected_fingerprint": current.data["fingerprint"],
            "stages": [{"id": stage.pk, "name": "EVTGC edited stage", "deadline": stage.deadline.isoformat(),
                        "shortlist_after": True},
                       {"id": final_stage.pk, "name": final_stage.name, "deadline": final_stage.deadline.isoformat(),
                        "requires_previous": True}]}
    extension = {"operation_id": str(uuid4()), "team_id": rows["team"].pk,
                 "until": (event.ends_at - timedelta(minutes=10)).isoformat(), "reason": "EVTGC extension"}
    triage = {"operation_id": str(uuid4()), "submission_ids": [project.pk], "triage": "eligible",
              "reason": "EVTGC reviewed the entry"}
    for name, kwargs, body, method in (("submission-stages", event_kwargs, edit, "put"),
                                       ("submission-stage-extensions", stage_kwargs, extension, "post"),
                                       ("submission-stage-triage", stage_kwargs, triage, "post")):
        result = request(client, name, kwargs, body, method)
        assert response_pair(result) == (200, None), (name, result.data)
    stage.refresh_from_db()
    entry.refresh_from_db()
    assert (stage.name, stage.version, entry.triage) == ("EVTGC edited stage", 2, "eligible")
    assert list(apps.get_model("events", "StageExtension").objects.filter(stage=stage).values_list(
        "team_id", "created_by_id", "reason")) == [(rows["team"].pk, actor.pk, "EVTGC extension")]
    preview = {"selection": "manual", "submission_ids": [project.pk]}
    previewed = request(client, "submission-stage-shortlist-preview", stage_kwargs, preview)
    assert response_pair(previewed) == (200, None), previewed.data
    applied = request(client, "submission-stage-shortlist-apply", stage_kwargs,
                      {**preview, "operation_id": str(uuid4()), "fingerprint": previewed.data["fingerprint"]})
    assert response_pair(applied) == (200, None), applied.data
    published = request(client, "submission-stage-shortlist-publish", stage_kwargs,
                        {"operation_id": str(uuid4()), "shortlist_id": applied.data["current"]["id"]})
    assert response_pair(published) == (200, None), published.data
    assert published.data["current"]["published_at"] is not None
    actions = ["event.submission_stages.updated", "event.submission_stage.extension_granted",
               "event.submission_triaged", "event.submission_stage.shortlist_applied",
               "event.submission_stage.shortlist_published"]
    assert list(apps.get_model("audit", "AuditLog").objects.filter(
        makerspace=space, actor=actor, action__in=actions).order_by("pk").values_list("action", flat=True)) == actions


@pytest.mark.parametrize("status", CLOSED)
def test_reinstating_an_ineligible_entry_applies_on_a_closed_event(status):
    space, client, _foreign, rows = staff_world(False)
    event, project = rows["event"], rows["submission"]
    stage = model("SubmissionStage").objects.create(event=event, position=1, name="EVTGC retained stage",
        deadline=event.ends_at - timedelta(minutes=10))
    entry = model("SubmissionStageEntry").objects.create(submission=project, stage=stage,
        current_snapshot=rows["snapshot"], submitted_at=timezone.now(), triage="ineligible")
    model("SnapshotStage").objects.create(snapshot=rows["snapshot"], stage=stage)
    project.triage = "ineligible"
    project.save(update_fields=["triage"])
    close(event, status)
    response = send(client, "admin-submissions-reinstate", {"pk": event.pk, "submission_id": project.pk},
                    command(reason="EVTGC staff reviewed reinstatement", stage_id=stage.pk))
    assert response_pair(response) == (200, None), response.data
    project.refresh_from_db()
    entry.refresh_from_db()
    assert (project.version, project.triage, entry.version, entry.triage) == (2, "eligible", 2, "eligible")
    assert audits(space, rows["role"].member, "event.submission_reinstated").count() == 1


@pytest.mark.parametrize("status", ["published", *CLOSED])
def test_triaging_a_submission_applies_in_every_event_state(status):
    space, client, _foreign, rows = staff_world(False)
    event, project = rows["event"], rows["submission"]
    stage = model("SubmissionStage").objects.create(event=event, position=1, name="EVTGC triage stage",
        deadline=event.ends_at - timedelta(minutes=10))
    entry = model("SubmissionStageEntry").objects.create(submission=project, stage=stage,
        current_snapshot=rows["snapshot"], submitted_at=timezone.now(), triage="pending")
    model("SnapshotStage").objects.create(snapshot=rows["snapshot"], stage=stage)
    event.status = status
    event.save(update_fields=["status"])
    response = send(client, "admin-submissions-triage", {"pk": event.pk, "submission_id": project.pk},
                    command(1, triage="ineligible", reason="EVTGC reviewed the entry", stage_id=stage.pk))
    assert response_pair(response) == (200, None), response.data
    project.refresh_from_db()
    entry.refresh_from_db()
    assert (project.triage, project.version, entry.triage) == ("ineligible", 2, "ineligible")
    assert (response.data["triage"], response.data["version"]) == ("ineligible", 2)
    assert audits(space, rows["role"].member, "event.submission_triaged").count() == 1
