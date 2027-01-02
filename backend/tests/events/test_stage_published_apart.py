"""B03 r3 F2: saving a published stage form reaches nobody before Publish. PostgreSQL."""
from datetime import timedelta
from uuid import uuid4

import pytest
from django.urls import reverse
from rest_framework.test import APIClient

from apps.events.staged_forms.definition_models import EventStageForm
from apps.events.staged_forms.stage_workflow import activate_locked
from apps.events.staged_forms.trigger_service import Participant
from tests.accounts.reauth_helpers import force_recent_authenticate

from .staged_forms.conftest import definition, participant, stage_env  # noqa: F401,F811
from .staged_forms.test_inline_submission import outer

pytestmark = pytest.mark.django_db


def send(method, url, body):
    operation = str(uuid4())
    return method(url, {**body, "operation_id": operation}, format="json", HTTP_IDEMPOTENCY_KEY=operation)


def test_a_saved_draft_waits_for_publish(stage_env):  # noqa: F811
    client = APIClient()
    force_recent_authenticate(client, stage_env.manager)
    row = definition(stage_env)
    first = row.current_revision
    url = reverse("admin-event-stage-form-detail", args=[stage_env.event.pk, row.pk])
    schema = {**first.schema, "questions": [{**first.schema["questions"][0], "label": "Changed"}]}
    saved = send(client.patch, url, {"expected_version": row.version, "schema": schema,
                                     "settings": {"title": "New title", "due_after_seconds": 60}})
    assert saved.status_code == 200, saved.data

    row = EventStageForm.objects.get(pk=row.pk)
    assert (row.title, row.due_after_seconds, row.published_revision_number) == ("checklist", 86400, None)
    staff = client.get(url).data
    assert (staff["title"], staff["due_after_seconds"], staff["unpublished_changes"]) == ("New title", 60, True)
    assert staff["schema"]["questions"][0]["label"] == "Changed"


def test_activation_uses_the_published_revision_until_republished(stage_env):  # noqa: F811
    client = APIClient()
    force_recent_authenticate(client, stage_env.manager)
    row = definition(stage_env, state="draft", published_at=None)
    first = row.current_revision
    args = [stage_env.event.pk, row.pk]
    publish = reverse("admin-event-stage-form-publish", args=args)
    assert send(client.post, publish, {"expected_version": row.version}).status_code == 200
    row.refresh_from_db()
    saved = send(client.patch, reverse("admin-event-stage-form-detail", args=args),
                 {"expected_version": row.version, "schema": first.schema, "settings": {}})
    assert saved.status_code == 200, saved.data

    registration, application = participant(stage_env)
    row = EventStageForm.objects.get(pk=row.pk)
    assert row.current_revision_id != first.pk
    with outer(stage_env) as (_event, locks):
        assignment = activate_locked(definition=row, locks=locks, due_at=stage_env.now + timedelta(days=2),
            subject=Participant(stage_env.event, stage_env.owner.pk, registration, application))
    assert assignment.pinned_form_revision_id == first.pk
    assert assignment.response.form_revision_id == first.pk
    assert send(client.post, publish, {"expected_version": row.version}).status_code == 200
    again = EventStageForm.objects.get(pk=row.pk)
    assert again.published_revision_number == 2 and again.published_at == row.published_at
