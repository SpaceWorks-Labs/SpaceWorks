"""EVT-GAP-D: the member stage-form draft, save and submit routes on a published, completed and cancelled event.

Observed contract: a draft is opened (201), saved (200) and submitted (200) on a published event AND on a completed one;
a CANCELLED event refuses all three with 409 `event_cancelled` and the response row stays at its version. Decision 1172:
only cancellation closes the owner's stage form; completion does not.
"""
from uuid import uuid4

import pytest
from django.urls import reverse
from rest_framework.test import APIClient

from apps.events.models import Event
from apps.events.staged_forms.response_models import StageFormResponse
from .conftest import definition, participant, payload

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_events]


def _command(row, version, assignment_version):
    data = payload(row, operation_id=str(uuid4()), expected_version=version, expected_assignment_version=assignment_version)
    data.pop("stage_form_id")
    return data


@pytest.mark.parametrize("status", ["published", "completed", "cancelled"])
def test_stage_draft_save_and_submit_apply_unless_the_event_is_cancelled(stage_env, status):
    env = stage_env
    participant(env)
    first, second = definition(env), definition(env, key="second")
    client = APIClient()
    client.force_authenticate(env.owner)
    base = {"makerspace_id": env.space.pk, "pk": env.event.pk}
    key = str(uuid4())
    opened = client.post(reverse("member-event-stage-draft", kwargs={**base, "stage_form_id": first.pk}),
                         {"operation_id": key, "expected_version": first.version}, format="json", HTTP_IDEMPOTENCY_KEY=key)
    assert (opened.status_code, opened.data["state"], opened.data["response_version"]) == (201, "open", 1), opened.data
    rid = opened.data["response_id"]
    Event.objects.filter(pk=env.event.pk).update(status=status)
    response = StageFormResponse.objects.get(pk=rid)
    assignment = response.assignment
    version, state = response.version, response.state
    key2 = str(uuid4())
    second_draft = client.post(reverse("member-event-stage-draft", kwargs={**base, "stage_form_id": second.pk}),
                               {"operation_id": key2, "expected_version": second.version}, format="json",
                               HTTP_IDEMPOTENCY_KEY=key2)
    saved_body = _command(first, version, assignment.version)
    saved = client.put(reverse("member-event-stage-response", kwargs={**base, "response_id": rid}), saved_body,
                       format="json", HTTP_IDEMPOTENCY_KEY=saved_body["operation_id"])
    if status == "cancelled":
        for refused in (second_draft, saved):
            assert (refused.status_code, refused.data["code"]) == (409, "event_cancelled"), refused.data
        submit_body = _command(first, version, assignment.version)
        submitted = client.post(reverse("member-event-stage-response-submit", kwargs={**base, "response_id": rid}),
                                submit_body, format="json", HTTP_IDEMPOTENCY_KEY=submit_body["operation_id"])
        assert (submitted.status_code, submitted.data["code"]) == (409, "event_cancelled"), submitted.data
        response.refresh_from_db()
        assert (response.version, response.state) == (version, state)
        return
    assert (second_draft.status_code, saved.status_code) == (201, 200), (second_draft.data, saved.data)
    response.refresh_from_db()
    assignment.refresh_from_db()
    submit_body = _command(first, response.version, assignment.version)
    submitted = client.post(reverse("member-event-stage-response-submit", kwargs={**base, "response_id": rid}),
                            submit_body, format="json", HTTP_IDEMPOTENCY_KEY=submit_body["operation_id"])
    assert submitted.status_code == 200, submitted.data
    response.refresh_from_db()
    assert response.state == "submitted" and response.version > version
