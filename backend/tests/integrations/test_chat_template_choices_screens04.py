"""screens-04 F22: the editor's list of features and events is exactly what the validator accepts."""

import pytest
from django.core.exceptions import ValidationError

from apps.integrations.chat_templates import chat_template_choices, validate_chat_template_string
from apps.integrations.chat_templates_catalog import PERSONAL_ONLY_EVENTS


def test_every_listed_choice_is_accepted_and_none_repeats():
    pairs = [(row["feature"], row["event"]) for row in chat_template_choices()]
    assert ("certifications", "expiring") in pairs
    assert len(pairs) == len(set(pairs))
    for feature, event in pairs:
        validate_chat_template_string(feature, event, "Hello")


def test_personal_only_events_are_never_offered():
    pairs = {(row["feature"], row["event"]) for row in chat_template_choices()}
    assert not pairs & set(PERSONAL_ONLY_EVENTS)


def test_a_typo_is_refused_by_the_server():
    with pytest.raises(ValidationError):
        validate_chat_template_string("hardware_requests", "requst_created", "Hello")
