"""A3 application review evidence, batch detail and staff offer commands."""
from datetime import timedelta

import base64

import pytest
from django.utils import timezone

from tests.events.route_helpers_cx11a_a3 import (
    admission_switches, audit, command, cycle, missing_event, model, prepare_admission, staff_world,
)

pytestmark = [pytest.mark.django_db, pytest.mark.area_events]
ALTERNATIVES = ("events.hackathons", "events.applications")


@pytest.fixture(autouse=True)
def credential_keys(settings):
    settings.EVENT_REGISTRATION_CREDENTIAL_KEY_VERSION = 1
    settings.EVENT_REGISTRATION_CREDENTIAL_KEYS = {"1": base64.b64encode(b"e" * 32).decode()}
    settings.EVENT_REGISTRATION_CREDENTIAL_DIGEST_KEY = base64.b64encode(b"d" * 32).decode()


@pytest.mark.parametrize("native", [False, True])
@pytest.mark.parametrize("operation", ["review-get", "review-patch", "decision-detail", "extend-rsvp", "rsvp-on-behalf"])
def test_staff_application_effects_keep_rows_and_refuse_off_receipts(operation, native):
    space, client, foreign, rows = staff_world(native)
    application = prepare_admission(rows)
    application.state, application.registration = "submitted", rows["registration"]
    application.save(update_fields=["state", "registration"])
    registration = rows["registration"]
    registration.status = "pending_approval"
    registration.save(update_fields=["status"])
    actor, event = rows["role"].member, rows["event"]
    kwargs, method, body = {"pk": event.pk}, "get", {}
    if operation.startswith("review"):
        config = rows["config"]
        config.review_rubric = {"revision": 1, "criteria": [{"key": "quality", "label": "Quality"}]}
        config.save(update_fields=["review_rubric"])
        assigned = model("ApplicationReviewAssignment").objects.create(event=event, application=application, reviewer=actor)
        kwargs["review_id"] = assigned.pk
        route = "admin-application-reviews"
        if operation == "review-patch":
            method, body = "patch", command(scores={"quality": 4}, notes="A3 private review")
    elif operation == "decision-detail":
        batch = model("ApplicationDecisionBatch").objects.create(event=event, actor=actor)
        decision = model("ApplicationDecision").objects.create(batch=batch, application=application,
            outcome="offer", reason_code="a3_reviewed", expected_subject_version=1)
        kwargs["batch_id"], route = batch.pk, "admin-application-decisions-detail"
    else:
        application.state, application.rsvp_due_at = "offered", timezone.now() + timedelta(minutes=30)
        application.save(update_fields=["state", "rsvp_due_at"])
        kwargs["application_id"], method = application.pk, "post"
        route = "admin-applications-" + operation
        body = command(reason_code="a3_staff_assisted", **(
            {"rsvp_due_at": (event.ends_at - timedelta(minutes=5)).isoformat()} if operation == "extend-rsvp"
            else {"decision": "accept"}))

    def inspect(response):
        application.refresh_from_db()
        registration.refresh_from_db()
        if operation.startswith("review"):
            assert [row["id"] for row in response.data["applications"]] == [application.pk]
            assigned.refresh_from_db()
            assert (assigned.version, assigned.state) == ((2, "submitted") if method == "patch" else (1, "assigned"))
            if method == "patch":
                review = model("ApplicationReview").objects.get(assignment=assigned)
                assert (review.scores, review.notes) == ({"quality": 4}, "A3 private review")
                assert audit(rows, "event.hackathon.review_submitted", assigned).count() == 1
        elif operation == "decision-detail":
            assert (response.data["id"], response.data["state"], response.data["version"]) == (batch.pk, "draft", 1)
            assert [(item["id"], item["application_id"], item["outcome"])
                    for item in response.data["decisions"]] == [(decision.pk, application.pk, "offer")]
        else:
            assert (response.data["id"], application.version) == (application.pk, 2)
            if operation == "extend-rsvp":
                assert application.rsvp_due_at == event.ends_at - timedelta(minutes=5)
                assert (application.state, registration.status) == ("offered", "pending_approval")
                assert audit(rows, "event.hackathon.rsvp_extended", application).count() == 1
            else:
                assert (application.state, registration.status) == ("confirmed", "registered")
                assert audit(rows, "event.hackathon.rsvp_accepted", application).get().meta["on_behalf"] is True
                assert audit(rows, "event.hackathon.application_confirmed", application).count() == 1
        if method != "get":
            assert model("EventCommandReceipt").objects.filter(event=event, actor=actor,
                operation_uuid=body["operation_id"]).count() == 1

    gates = admission_switches()
    if operation == "rsvp-on-behalf":
        gates = (*gates, ("membership", (403, "membership_required")))
    # Decision 591(e) (481/494): the browser outsider has no standing and gets the canonical 404;
    # the native foreign client keeps its exact permission refusal.
    foreign_pair = (403, "permission_denied") if native else (404, "not_found")
    cycle(space, client, route, kwargs, body, inspect, gates=gates, method=method,
          foreign=foreign, foreign_pair=foreign_pair, missing=missing_event(kwargs), alternatives=ALTERNATIVES)
