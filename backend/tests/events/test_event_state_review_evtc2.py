"""EVT-GAP-C2: application review assignment and stage review submission by event state (decision 1172).

`review_workflow.assign` reads the application rows, the reviewer authority and the config version; the stage review submit
reads the stage state, the assignment and the frozen criteria. Neither reads `Event.status`, so a published, a cancelled and a
completed event give the same exact row and audit effect.
"""
import pytest
from django.apps import apps

from tests.events.route_helpers_cx11a_a3 import audit, command, model, prepare_admission, send, staff_world
from tests.events.test_application_staff_routes_cx11a_a3 import credential_keys  # noqa: F401 - autouse fixture
from tests.modules.switch_matrix_object_helpers import response_pair

pytestmark = [pytest.mark.django_db, pytest.mark.area_events]
STATES = ["published", "cancelled", "completed"]


def _close(event, status):
    event.status = status
    event.save(update_fields=["status"])


@pytest.mark.parametrize("status", STATES)
def test_review_assignment_applies_in_every_event_state(status):
    space, client, _foreign, rows = staff_world(False)
    event, config, actor = rows["event"], rows["config"], rows["role"].member
    application = prepare_admission(rows)
    application.state, application.registration = "submitted", rows["registration"]
    application.save(update_fields=["state", "registration"])
    config.review_count = 1  # the default is two distinct reviewers; one staff reviewer completes the coverage
    config.save(update_fields=["review_count"])
    _close(event, status)
    response = send(client, "admin-application-review-assign", {"pk": event.pk},
                    command(config.version, subjects=[{"application_id": application.pk}], reviewer_ids=[actor.pk]))
    assert response_pair(response) == (200, None), response.data
    assert response.data == {"missing_coverage": []}
    assigned = model("ApplicationReviewAssignment").objects.get(event=event, application=application)
    assert (assigned.reviewer_id, assigned.round, assigned.state) == (actor.pk, 1, "assigned")
    assert audit(rows, "event.hackathon.review_assigned", assigned).count() == 1


@pytest.mark.parametrize("status", STATES)
def test_stage_review_submit_applies_in_every_event_state(status):
    space, client, _foreign, rows = staff_world(False)
    stage, actor, event = rows["admission_stage"], rows["role"].member, rows["event"]
    type(stage).objects.filter(pk=stage.pk).update(state="open", criteria=[{"key": "quality", "label": "Quality"}])
    apps.get_model("events", "AdmissionStageReviewer").objects.create(stage=stage, reviewer=actor, added_by=actor)
    app = apps.get_model("events", "HackathonApplication").objects.get(event=event, member=rows["membership"].user)
    assignment = apps.get_model("events", "AdmissionStageAssignment").objects.create(
        stage=stage, application=app, reviewer=actor, plan_fingerprint="a" * 64)
    _close(event, status)
    response = send(client, "admin-application-stage-review-submit",
                    {"pk": event.pk, "stage_id": stage.pk, "assignment_id": assignment.pk},
                    {"scores": {"quality": 4}, "notes": "EVTC2 stage review"})
    assert response_pair(response) == (200, None), response.data
    assert (response.data["id"], response.data["state"], response.data["scores"]) == (
        assignment.pk, "submitted", {"quality": 4})
    review = apps.get_model("events", "AdmissionStageReview").objects.get(assignment=assignment)
    assert (review.scores, review.notes) == ({"quality": 4}, "EVTC2 stage review")
    stage.refresh_from_db()
    assert stage.frozen_at is not None
    assert audit(rows, "event.admission_stage.review_submitted", assignment).count() == 1
