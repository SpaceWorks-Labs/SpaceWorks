"""The Requests hub hands over the version that is approved, and says when there are answers to read (decision 2359)."""
import json

import pytest

from apps.events.models import EventRegistration
from apps.operations.requests_hub.sources_events import EVENT_REGISTRATION
from apps.operations.serializers_requests_hub import HubRowSerializer

from . import event_forms
from .schema import answer_problems, as_json, fixture
from .test_answer_edits import FORM, stored_snapshot


def hub_row(answers):
    row = EventRegistration(pk=31, event=event_forms.event(FORM), status="pending_approval", version=7,
                            created_at=event_forms.START, custom_answers=answers)
    return as_json(HubRowSerializer(EVENT_REGISTRATION.project(row, event_forms.START)).data)


def test_the_fixture_the_web_tests_use_is_the_real_answer():
    saved = fixture("hub-registration-row.json")
    assert saved == hub_row(stored_snapshot()) and answer_problems(HubRowSerializer(), saved) == []
    assert (saved["version"], saved["has_answers"]) == (7, True)
    assert "Otters" not in json.dumps(saved) and "Nuts" not in json.dumps(saved)


@pytest.mark.parametrize("answers", [None, {}, {"version": 2, "answers": []}])
def test_a_registration_without_answers_says_so(answers):
    assert hub_row(answers)["has_answers"] is False
