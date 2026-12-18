"""EVT-GAP-C2: application decision preview, stage, cancel and release by event state (decision 1172).

Preview, stage and cancel read the application rows and the draft batch, never `Event.status`: a published, a cancelled and a
completed event give the same exact effect. Release is the status-aware step (`admission_decisions.release_decision_locked`):
it needs a PUBLISHED event that has not ended, so a cancelled or completed event refuses it 409 `applications_closed`, rolls
the whole batch back and leaves the draft staged.
"""
from datetime import timedelta

import pytest
from django.utils import timezone

from tests.events.route_helpers_cx11a_a3 import audit, command, model, prepare_admission, send, staff_world
from tests.events.test_application_staff_routes_cx11a_a3 import credential_keys  # noqa: F401 - autouse fixture
from tests.modules.switch_matrix_object_helpers import response_pair

pytestmark = [pytest.mark.django_db, pytest.mark.area_events]
STATES = ["published", "cancelled", "completed"]
OVERRIDE = "evtc2_reviewed"


def _world(status):
    space, client, _foreign, rows = staff_world(False)
    event = rows["event"]
    application = prepare_admission(rows)
    application.state, application.registration = "submitted", rows["registration"]
    application.save(update_fields=["state", "registration"])
    registration = rows["registration"]
    registration.status = "pending_approval"
    registration.save(update_fields=["status"])
    event.status = status
    event.save(update_fields=["status"])
    return space, client, rows, event, application


def _item(application):
    return {"application_id": application.pk, "expected_version": application.version, "outcome": "offer",
            "reason_code": "evtc2_reviewed", "review_override_code": OVERRIDE}


@pytest.mark.parametrize("status", STATES)
def test_preview_writes_nothing_and_stage_then_cancel_apply_in_every_event_state(status):
    space, client, rows, event, application = _world(status)
    kwargs = {"pk": event.pk}
    preview_body = command(0, decisions=[_item(application)])
    preview = send(client, "admin-application-decisions-preview", kwargs, preview_body)
    assert response_pair(preview) == (200, None), preview.data
    assert set(preview.data) == {"counts", "selection"}
    # The preview records its response for replay and leaves the decision batch untouched.
    receipt = model("EventCommandReceipt").objects.get(
        event=event, actor=rows["role"].member, operation_uuid=preview_body["operation_id"])
    assert receipt.response_reference == preview.data
    assert not model("ApplicationDecisionBatch").objects.filter(event=event).exists()
    staged = send(client, "admin-application-decisions-stage", kwargs, command(0, decisions=[_item(application)]))
    assert response_pair(staged) == (201, None), staged.data
    batch = model("ApplicationDecisionBatch").objects.get(pk=staged.data["id"], event=event)
    assert (batch.state, batch.version, staged.data["allowed_actions"]) == ("draft", 1, ["release", "cancel"])
    decision = batch.decisions.get()
    assert (decision.application_id, decision.outcome, decision.active_draft, decision.review_override_code) == (
        application.pk, "offer", True, OVERRIDE)
    assert audit(rows, "event.hackathon.decisions_staged", batch).count() == 1
    cancelled = send(client, "admin-application-decisions-cancel", kwargs, command(1, batch_id=batch.pk))
    assert response_pair(cancelled) == (200, None), cancelled.data
    batch.refresh_from_db()
    decision.refresh_from_db()
    assert (batch.state, batch.version, decision.active_draft) == ("cancelled", 2, False)
    application.refresh_from_db()
    assert application.state == "submitted"
    assert audit(rows, "event.hackathon.decisions_cancelled", batch).count() == 1


def test_release_offers_the_application_on_a_published_event():
    space, client, rows, event, application = _world("published")
    event.ends_at = timezone.now() + timedelta(days=2)
    event.save(update_fields=["ends_at"])
    version = application.version
    staged = send(client, "admin-application-decisions-stage", {"pk": event.pk},
                  command(0, decisions=[_item(application)]))
    assert response_pair(staged) == (201, None), staged.data
    released = send(client, "admin-application-decisions-release", {"pk": event.pk},
                    command(1, batch_id=staged.data["id"]))
    assert response_pair(released) == (200, None), released.data
    application.refresh_from_db()
    batch = model("ApplicationDecisionBatch").objects.get(pk=staged.data["id"])
    assert (application.state, application.version, batch.state) == ("offered", version + 1, "committed")
    assert application.rsvp_due_at is not None
    assert audit(rows, "event.hackathon.decision_released", application).count() == 1
    assert audit(rows, "event.hackathon.decisions_committed", batch).count() == 1


@pytest.mark.parametrize("status", ["cancelled", "completed"])
def test_release_is_refused_applications_closed_on_a_closed_event_and_keeps_the_draft(status):
    space, client, rows, event, application = _world("published")
    version = application.version
    staged = send(client, "admin-application-decisions-stage", {"pk": event.pk},
                  command(0, decisions=[_item(application)]))
    assert response_pair(staged) == (201, None), staged.data
    event.status = status
    event.save(update_fields=["status"])
    refused = send(client, "admin-application-decisions-release", {"pk": event.pk},
                   command(1, batch_id=staged.data["id"]))
    assert response_pair(refused) == (409, "applications_closed"), refused.data
    application.refresh_from_db()
    batch = model("ApplicationDecisionBatch").objects.get(pk=staged.data["id"])
    assert (application.state, application.version, batch.state, batch.version) == ("submitted", version, "draft", 1)
    assert batch.decisions.get().active_draft is True
