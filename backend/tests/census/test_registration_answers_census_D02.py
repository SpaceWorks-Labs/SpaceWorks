"""Round 7: staff answer edit accepts an operation_id that it never honours.

RegistrationAnswersSerializer inherits RegistrationFormInput.operation_id
(serializers_registration_form.py:9), so the route documents a keyed command,
but services_registration_tools.edit_registration_answers (lines 92-101)
ignores the key: an identical retry bumps the registration version and audits
again, and a changed edit under the same key is applied instead of refused.
"""
from uuid import uuid4

import pytest
from django.urls import reverse

from apps.audit.models import AuditLog
from apps.events.models import EventRegistration
from tests.census.defects_census_D02 import ReplayMismatch, replay_assertion
from tests.census.effects_census_D02 import effects, unchanged
from tests.census.fixtures_census_D02 import no_network  # noqa: F401
from tests.events.checkin_helpers import client_for, make_event, make_member, make_space, make_staff, register

pytestmark = [pytest.mark.django_db, pytest.mark.area_events, pytest.mark.area_audit]
CASES = {"apps.events.views_staff_tools.EventRegistrationAnswersView:PATCH": ("same", "changed")}


@pytest.mark.parametrize("changed", [False, True], ids=["identical", "changed-canonical-answer"])
def test_answer_edit_retry_and_changed_edit_under_one_operation_id(changed):
    from apps.forms_schema.validation import validate_answers
    space = make_space("d02-answers")
    schema = [{"id": "answer", "label": "Answer", "type": "short_text", "required": True, "options": []}]
    event = make_event(space, custom_form=schema)
    original, different = {"answer": "first"}, {"answer": "second"}
    assert validate_answers(schema, original) != validate_answers(schema, different)
    registration = register(event, make_member(space, "d02-answers-member"))
    client = client_for(make_staff(space))
    url = reverse("admin-event-registration-answers", kwargs={"pk": registration.pk})
    body = {"operation_id": str(uuid4()), "custom_answers": original}
    version = registration.version
    first = client.patch(url, body, format="json")
    assert first.status_code == 200, first.data
    assert EventRegistration.objects.values_list("version", flat=True).get(pk=registration.pk) == version + 1
    assert AuditLog.objects.filter(action="event.registration_answers_edited",
                                   target_id=str(registration.pk)).count() == 1
    before = effects()
    retry_body = {**body, "custom_answers": different} if changed else body
    replay = client.patch(url, retry_body, format="json")
    with replay_assertion():
        if changed:
            assert (replay.status_code, replay.data.get("code")) == (409, "idempotency_conflict")
        else:
            assert (replay.status_code, replay.data) == (200, first.data)
        unchanged(before)
