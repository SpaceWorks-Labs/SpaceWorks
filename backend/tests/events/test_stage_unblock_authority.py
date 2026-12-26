"""B03 r3 F4: only someone who runs admissions can switch a blocking stage form off. PostgreSQL."""
from uuid import uuid4

import pytest
from django.urls import reverse
from rest_framework.test import APIClient

from apps.events import event_authority
from apps.events.staged_forms.definition_models import EventStageForm
from tests.accounts.reauth_helpers import force_recent_authenticate

from .staged_forms.conftest import definition, stage_env  # noqa: F401,F811

pytestmark = pytest.mark.django_db


# Not named `settings`: that would replace the settings fixture every test uses.
@pytest.mark.parametrize("changes", [{"missed_action": "warn"}, {"title": "Renamed"}])
def test_an_editor_cannot_change_a_blocking_form(stage_env, monkeypatch, changes):  # noqa: F811
    client = APIClient()
    force_recent_authenticate(client, stage_env.manager)
    row = definition(stage_env, required=True, missed_action="block", blocked_actions=["check_in"])
    monkeypatch.setattr(event_authority, "can_manage_grants", lambda actor, event: False)
    operation = str(uuid4())
    response = client.patch(reverse("admin-event-stage-form-detail", args=[stage_env.event.pk, row.pk]),
        {"expected_version": row.version, "operation_id": operation, "settings": changes},
        format="json", HTTP_IDEMPOTENCY_KEY=operation)

    assert response.status_code == 403, response.data
    assert response.data["code"] == "full_manager_required"
    unchanged = EventStageForm.objects.get(pk=row.pk)
    assert unchanged.missed_action == "block" and unchanged.draft_settings is None
