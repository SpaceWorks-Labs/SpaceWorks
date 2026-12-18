"""EVT-GAP-C: application review stages, reviews and staff RSVP commands by event state (decision 1172).

Live proofs: `test_nested_switch_commands_cx11a.py` (stage panel and assignment) and
`test_application_staff_routes_cx11a_a3.py` (review PATCH, extend RSVP, RSVP on behalf). The stage editor, the panel,
the assignment planner, a review submission and the staff-assisted RSVP read the application and stage rows, never
`Event.status`, so a published, a cancelled and a completed event give the same exact effect and audit row. Deciding
(`admission_decisions.py`) is the status-aware step and is outside these routes.
"""
from datetime import timedelta

import pytest
from django.apps import apps
from django.utils import timezone

from tests.accounts.account_factories import make_staff
from tests.events.route_helpers_cx11a_a3 import audit, command, model, prepare_admission, send, staff_world
from tests.events.test_application_staff_routes_cx11a_a3 import credential_keys  # noqa: F401 - autouse fixture
from tests.modules.switch_matrix_object_helpers import response_pair

pytestmark = [pytest.mark.django_db, pytest.mark.area_events]
STATES = ["published", "cancelled", "completed"]


def _world(status):
    space, client, _foreign, rows = staff_world(False)
    event = rows["event"]
    event.status = status
    event.save(update_fields=["status"])
    application = prepare_admission(rows)
    application.state, application.registration = "submitted", rows["registration"]
    application.save(update_fields=["state", "registration"])
    return space, client, rows, event, application


@pytest.mark.parametrize("status", STATES)
def test_stage_create_edit_panel_and_assignment_apply_in_every_event_state(status):
    space, client, rows, event, application = _world(status)
    actor, stage = rows["role"].member, rows["admission_stage"]
    created = send(client, "admin-application-stages", {"pk": event.pk}, command(0, name="EVTGC stage"))
    assert response_pair(created) == (201, None), created.data
    extra = model("AdmissionStage").objects.get(pk=created.data["id"], event=event)
    assert (extra.name, extra.position) == ("EVTGC stage", 2)
    assert audit(rows, "event.admission_stage.created", extra).count() == 1
    renamed = send(client, "admin-application-stage-detail", {"pk": event.pk, "stage_id": extra.pk},
                   command(extra.version, name="EVTGC renamed stage"), "patch")
    assert response_pair(renamed) == (200, None), renamed.data
    extra.refresh_from_db()
    assert (extra.name, extra.version) == ("EVTGC renamed stage", 2)
    reviewer = make_staff(space, username="evtgc-stage-reviewer", access_status="active")
    kwargs = {"pk": event.pk, "stage_id": stage.pk}
    panel = send(client, "admin-application-stage-panel", kwargs, command(1, reviewer_ids=[reviewer.pk]), "put")
    assert response_pair(panel) == (200, None), panel.data
    assert [r["reviewer_id"] for r in panel.data["panel"]] == [reviewer.pk]
    preview_body = {"seed": "evtgc", "strategy": "random"}
    preview = send(client, "admin-application-stage-assignment-preview", kwargs, preview_body)
    assert response_pair(preview) == (200, None), preview.data
    assert preview.data["pairs"] == [{"application_id": application.pk, "reviewer_id": reviewer.pk}]
    applied = send(client, "admin-application-stage-assignment-apply", kwargs,
                   command(2, **preview_body, fingerprint=preview.data["fingerprint"]))
    assert response_pair(applied) == (200, None), applied.data
    assert (applied.data["stage"]["version"], applied.data["created"]) == (3, 1)
    assert list(model("AdmissionStageAssignment").objects.filter(stage=stage).values_list(
        "application_id", "reviewer_id", "state")) == [(application.pk, reviewer.pk, "assigned")]
    assert audit(rows, "event.admission_stage.panel_changed", stage).count() == 1
    assert audit(rows, "event.admission_stage.assigned", stage).count() == 1
    assert actor.pk


@pytest.mark.parametrize("status", STATES)
@pytest.mark.parametrize("operation", ["review-patch", "extend-rsvp", "rsvp-on-behalf"])
def test_review_and_staff_assisted_rsvp_apply_in_every_event_state(operation, status):
    space, client, rows, event, application = _world(status)
    registration = rows["registration"]
    registration.status = "pending_approval"
    registration.save(update_fields=["status"])
    kwargs = {"pk": event.pk}
    if operation == "review-patch":
        config = rows["config"]
        config.review_rubric = {"revision": 1, "criteria": [{"key": "quality", "label": "Quality"}]}
        config.save(update_fields=["review_rubric"])
        assigned = model("ApplicationReviewAssignment").objects.create(
            event=event, application=application, reviewer=rows["role"].member)
        kwargs["review_id"] = assigned.pk
        response = send(client, "admin-application-reviews", kwargs,
                        command(scores={"quality": 4}, notes="EVTGC private review"), "patch")
        assert response_pair(response) == (200, None), response.data
        assigned.refresh_from_db()
        assert (assigned.version, assigned.state) == (2, "submitted")
        review = model("ApplicationReview").objects.get(assignment=assigned)
        assert (review.scores, review.notes) == ({"quality": 4}, "EVTGC private review")
        assert audit(rows, "event.hackathon.review_submitted", assigned).count() == 1
        return
    application.state, application.rsvp_due_at = "offered", timezone.now() + timedelta(minutes=30)
    application.save(update_fields=["state", "rsvp_due_at"])
    kwargs["application_id"] = application.pk
    extra = ({"rsvp_due_at": (event.ends_at - timedelta(minutes=5)).isoformat()} if operation == "extend-rsvp"
             else {"decision": "accept"})
    response = send(client, "admin-applications-" + operation, kwargs, command(reason_code="evtgc_staff_assisted", **extra))
    if operation == "rsvp-on-behalf" and status != "published":
        # The one status-aware step: a cancelled or completed event cannot confirm a place on someone's behalf.
        assert response_pair(response) == (409, "invalid_transition"), response.data
        application.refresh_from_db()
        registration.refresh_from_db()
        assert (application.state, application.version, registration.status) == ("offered", 1, "pending_approval")
        assert audit(rows, "event.hackathon.application_confirmed", application).count() == 0
        return
    assert response_pair(response) == (200, None), response.data
    application.refresh_from_db()
    registration.refresh_from_db()
    assert (response.data["id"], application.version) == (application.pk, 2)
    if operation == "extend-rsvp":
        assert application.rsvp_due_at == event.ends_at - timedelta(minutes=5)
        assert (application.state, registration.status) == ("offered", "pending_approval")
        assert audit(rows, "event.hackathon.rsvp_extended", application).count() == 1
    else:
        assert (application.state, registration.status) == ("confirmed", "registered")
        assert audit(rows, "event.hackathon.application_confirmed", application).count() == 1
    assert apps.get_model("events", "EventCommandReceipt").objects.filter(event=event).exists()
