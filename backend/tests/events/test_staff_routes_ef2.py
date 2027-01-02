"""EVT-FINISH-2 staff-route cells: application review and stage review tenancy (decisions 494, 506, 625, 1215, 1232).

* Application review PATCH and stage review submit are admission routes: a foreign-space staff caller is answered exactly like a
  missing event id, a uniform 404 `not_found` with identical bodies (decision 591(e): the application routes keep 404, unlike the
  403 of the other event-ID staff routes, 506/625; no existence oracle). The HOME CONTROL is the assigned reviewer's own submit (200); a missing review / assignment id
  under the real event answers the home caller 404 `not_found`.
"""
import pytest
from django.apps import apps

from tests.events.route_helpers_cx11a_a2 import model
from tests.events.route_helpers_cx11a_a3 import command, send, staff_world
from tests.events.test_application_staff_routes_cx11a_a3 import credential_keys  # noqa: F401 - autouse fixture
from tests.events.test_fix_events_2_admission_and_insights import _panel
from tests.events.route_helpers_cx11a_a3 import prepare_admission
from tests.modules.switch_matrix_object_helpers import response_pair

pytestmark = [pytest.mark.django_db, pytest.mark.area_events]
MISSING = 2147483647
UNIFORM = (404, "not_found")


def _assert_foreign_equals_missing(foreign, route, kwargs, body, method="post"):
    real = send(foreign, route, kwargs, body, method)
    absent = send(foreign, route, {**kwargs, "pk": MISSING}, body, method)
    assert response_pair(real) == response_pair(absent) == UNIFORM, (real.data, absent.data)
    assert real.content == absent.content


def test_an_application_review_answers_a_foreign_space_exactly_like_a_missing_event():
    space, client, foreign, rows = staff_world(False)
    event, config, actor = rows["event"], rows["config"], rows["role"].member
    application = prepare_admission(rows)
    application.state, application.registration = "submitted", rows["registration"]
    application.save(update_fields=["state", "registration"])
    config.review_rubric = {"revision": 1, "criteria": [{"key": "quality", "label": "Quality"}]}
    config.save(update_fields=["review_rubric"])
    assigned = model("ApplicationReviewAssignment").objects.create(event=event, application=application, reviewer=actor)
    kwargs = {"pk": event.pk, "review_id": assigned.pk}
    body = command(scores={"quality": 4}, notes="EF2 private review")
    _assert_foreign_equals_missing(foreign, "admin-application-reviews", kwargs, body, "patch")
    assigned.refresh_from_db()
    assert (assigned.version, assigned.state) == (1, "assigned")
    gone = send(client, "admin-application-reviews", {**kwargs, "review_id": MISSING}, body, "patch")
    assert response_pair(gone) == (404, "not_found"), gone.data
    home = send(client, "admin-application-reviews", kwargs, body, "patch")
    assert response_pair(home) == (200, None), home.data
    assigned.refresh_from_db()
    assert (assigned.version, assigned.state) == (2, "submitted")


def test_a_stage_review_submit_answers_a_foreign_space_exactly_like_a_missing_event():
    space, client, foreign, rows = staff_world(False)
    stage, assignment = _panel(rows, rows["role"].member)
    kwargs = {"pk": rows["event"].pk, "stage_id": stage.pk, "assignment_id": assignment.pk}
    body = {"scores": {"quality": 4}, "notes": "EF2 stage review"}
    _assert_foreign_equals_missing(foreign, "admin-application-stage-review-submit", kwargs, body)
    review = apps.get_model("events", "AdmissionStageReview")
    assert not review.objects.exists()
    gone = send(client, "admin-application-stage-review-submit", {**kwargs, "assignment_id": MISSING}, body)
    assert response_pair(gone) == (404, "not_found"), gone.data
    home = send(client, "admin-application-stage-review-submit", kwargs, body)
    assert response_pair(home) == (200, None), home.data
    assert review.objects.get(assignment=assignment).notes == "EF2 stage review"
