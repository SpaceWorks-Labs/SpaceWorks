"""B03 r2 F5 through the API: the console gets the buttons and fields its commands need."""
from datetime import timedelta
from uuid import uuid4

import pytest
from django.urls import reverse
from rest_framework.test import APIClient

from apps.events.staged_forms.response_models import StageFormAssignment
from apps.events.staged_forms.stage_workflow import activate_locked
from apps.events.staged_forms.trigger_service import Participant
from tests.accounts.reauth_helpers import force_recent_authenticate

from .staged_forms.conftest import definition, participant, stage_env  # noqa: F401
from .staged_forms.test_inline_submission import outer

pytestmark = pytest.mark.django_db


def post(client, url, body):
    operation = str(uuid4())
    return client.post(url, {**body, "operation_id": operation}, format="json", HTTP_IDEMPOTENCY_KEY=operation)


def test_publish_then_activate_is_offered_and_the_list_drives_an_extension(stage_env):  # noqa: F811
    client = APIClient()
    force_recent_authenticate(client, stage_env.manager)
    row = definition(stage_env, state="draft", published_at=None)
    url = reverse("admin-event-stage-form-detail", args=[stage_env.event.pk, row.pk])
    before = client.get(url).data
    assert {"stage_edit", "stage_publish"} <= set(before["allowed_actions"])
    assert "stage_activate" not in before["allowed_actions"] and before["published_revisions"] == []

    published = post(client, reverse("admin-event-stage-form-publish", args=[stage_env.event.pk, row.pk]),
                     {"expected_version": before["version"]})
    assert published.status_code == 200, published.data
    after = client.get(url).data
    assert {"stage_activate", "stage_retire"} <= set(after["allowed_actions"])
    assert [item["id"] for item in after["published_revisions"]] == [row.current_revision_id]

    registration, application = participant(stage_env)
    row.refresh_from_db()
    with outer(stage_env) as (_event, locks):
        activate_locked(definition=row, locks=locks, due_at=stage_env.now + timedelta(days=2),
                        subject=Participant(stage_env.event, stage_env.owner.pk, registration, application))
    listed = client.get(reverse("admin-event-stage-assignment-list", args=[stage_env.event.pk])).data["results"][0]
    assert listed["owner_label"] and "extend" in listed["allowed_actions"]
    assert [item["id"] for item in listed["published_revisions"]] == [row.current_revision_id]
    extended = post(client, reverse("admin-event-stage-assignment-extend", args=[stage_env.event.pk, listed["id"]]), {
        "expected_version": listed["version"], "expected_response_version": listed["response_version"],
        "expected_stage_form_version": listed["stage_form_version"], "reason_code": "deadline_extension",
        "reason": "More time", "confirmed": True, "due_at": (stage_env.now + timedelta(days=3)).isoformat()})
    assert extended.status_code == 200, extended.data
    assert StageFormAssignment.objects.get(pk=listed["id"]).due_revision == 2
