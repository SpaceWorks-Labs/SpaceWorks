from uuid import uuid4

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from rest_framework.test import APIRequestFactory, force_authenticate

from apps.audit.services import record
from apps.events.staged_forms.response_workflow import prepare, save
from apps.events.staged_forms.stage_workflow import activate_locked
from apps.events.staged_forms.trigger_service import Participant, registration_accepted_at
from apps.events.staged_forms.views_admin import StageAssignmentListView

from .conftest import definition, participant, payload
from .test_inline_submission import outer


@pytest.mark.django_db(transaction=True)
def test_acceptance_clock_uses_reacceptance_into_a_held_place(stage_env):
    env = stage_env
    registration, _ = participant(env, status="rejected")
    for status in ("waitlisted", "registered"):
        marker = record(env.manager, "event.registration_reaccepted", makerspace=env.space,
                        target=registration, meta={"new_status": status})
        expected = registration.created_at if status == "waitlisted" else marker.created_at
        assert registration_accepted_at(registration) == expected


@pytest.mark.django_db(transaction=True)
def test_assignment_list_query_count_is_independent_of_submitted_rows(stage_env):
    env = stage_env
    registration, application = participant(env)

    def submit(key):
        form = definition(env, key=key)
        with outer(env) as (event, locks):
            assignment = activate_locked(
                definition=form, subject=Participant(event, env.owner.pk, registration, application), locks=locks,
            )
        response = assignment.response
        data = payload(form, operation_id=uuid4(), expected_version=response.version,
                       expected_assignment_version=assignment.version)
        prepared = prepare(response=response, actor=env.owner, data=data, operation_id=data["operation_id"])
        save(event_id=env.event.pk, actor=env.owner, response_id=response.pk, data=data, prepared=prepared)
        return response.pk

    def list_assignments(expected_ids):
        request = APIRequestFactory().get("/stage-assignments/")
        force_authenticate(request, user=env.manager)
        with CaptureQueriesContext(connection) as captured:
            response = StageAssignmentListView.as_view()(request, pk=env.event.pk)
        assert response.status_code == 200
        assert [(row["response_id"], row["response_revision"]) for row in response.data["results"]] == [
            (pk, 1) for pk in expected_ids
        ]
        return len(captured)

    first = submit("first")
    baseline = list_assignments([first])
    second = submit("second")
    assert list_assignments([first, second]) == baseline
