"""A version 2 registration form reaches every reader: partner members, staff and printed badges (api-contract F1-F3)."""
import json
from types import SimpleNamespace
from uuid import uuid4

import pytest
from rest_framework.exceptions import ValidationError

from apps.events.badge_snapshot import answer_values
from apps.events.badge_templates import normalize_badge_template, stored_badge_template
from apps.events.serializers_collaborators import (
    CollaborativeEventRegistrationInputSerializer,
    CollaborativeEventSerializer,
)
from apps.events.serializers_registration_admin import EventStaffRegistrationSerializer
from apps.events.services_badges import _field_values
from apps.forms_schema.questions import badge_questions, form_questions
from apps.forms_schema.submission import validate_submission
from apps.forms_schema.validation import validate_answers, validate_form_schema

from . import event_forms
from .schema import FIXTURES, answer_problems, as_json, fixture


@pytest.fixture(autouse=True)
def ages_are_collected(settings):
    """The fixtures show a server with encryption on; without it an age question is not offered."""
    settings.PII_ENCRYPTION_ENABLED = True

FORMS = event_forms.stored_forms()


def test_the_stored_form_fixture_is_what_the_server_stores():
    assert fixture("event-form-v2.json") == as_json(FORMS)


def test_the_partner_event_fixture_is_the_real_answer():
    answer = as_json(event_forms.collaborative_event(FORMS["form_with_age"]))
    assert fixture("collaborative-event-form-v2.json") == answer
    assert answer_problems(CollaborativeEventSerializer(), answer) == []


def test_a_version_one_form_and_no_form_match_the_documented_answer_too():
    legacy = [{"id": "q1", "label": "Shirt", "type": "short_text", "options": [], "required": True}]
    for form in (None, legacy):
        answer = as_json(event_forms.collaborative_event(form))
        assert answer["custom_form"] == form
        assert answer_problems(CollaborativeEventSerializer(), answer) == []


@pytest.mark.parametrize("who,serializer,form", [
    ("member", CollaborativeEventRegistrationInputSerializer, "form_with_age"),
    ("staff", EventStaffRegistrationSerializer, "form"),
])
def test_the_body_each_screen_sends_is_accepted(who, serializer, form):
    body = {**fixture("event-registration-requests.json")[who], "operation_id": str(uuid4())}
    data = serializer(data=body, context={"event": event_forms.event(FORMS[form])})
    data.is_valid(raise_exception=True)
    payload = data.validated_data["form_payload"]
    assert payload["operation_id"]
    if who == "staff":  # services_registration_preparation refuses anything private to the member
        assert not any(payload["save_choices"].values()) and not payload["derivations"]
    result = validate_submission(schema=FORMS[form], payload=payload)
    assert result.visible_question_ids


def test_question_list_reads_both_versions():
    assert [q["id"] for q in form_questions(FORMS["form"])] == ["team", "track", "board", "school", "allergy"]
    assert form_questions([{"id": "q1"}]) == [{"id": "q1"}]
    assert form_questions(None) == form_questions({}) == []


def test_badges_offer_only_marked_answers_of_a_version_two_form():
    event = SimpleNamespace(custom_form=FORMS["form"], badge_template=None)
    assert [q["id"] for q in badge_questions(event.custom_form)] == ["team", "track"]
    assert normalize_badge_template({"fields": ["name", "custom:track"]}, event)["fields"] == ["name", "custom:track"]
    for unmarked in ("board", "allergy", "schema_version"):
        with pytest.raises(ValidationError):
            normalize_badge_template({"fields": ["name", f"custom:{unmarked}"]}, event)


def test_a_layout_saved_before_the_upgrade_still_opens_and_drops_what_may_not_print():
    legacy = SimpleNamespace(custom_form=[{"id": "team", "label": "Team"}, {"id": "board", "label": "Board"}])
    saved = normalize_badge_template({"fields": ["name", "custom:team", "custom:board"]}, legacy)
    event = SimpleNamespace(custom_form=FORMS["form"], badge_template=saved)
    result = normalize_badge_template(stored_badge_template(event), event)
    assert result["fields"] == ["name", "custom:team"]
    assert [item["field"] for item in result["elements"]] == ["name", "custom:team"]
    only = SimpleNamespace(custom_form=FORMS["form"],
                           badge_template=normalize_badge_template({"fields": ["custom:board"]}, legacy))
    assert normalize_badge_template(stored_badge_template(only), only)["fields"] == ["name"]


def test_a_badge_prints_the_choice_label_not_its_option_id():
    snapshot = validate_submission(schema=FORMS["form"], payload={
        "answers": {"team": "Otters", "track": {"option_id": "hw"}, "board": "ESP32"}}).snapshot
    row = SimpleNamespace(pk=1, name="Ada", email="", phone="", custom_answers=snapshot)
    printed = _field_values(event_forms.event(FORMS["form"]), row, ["custom:team", "custom:track"])
    assert printed == (("Team name", "Otters"), ("Track", "Hardware"))


def _answers_of(form, answers):
    return SimpleNamespace(custom_answers=validate_submission(schema=form, payload={"answers": answers}).snapshot)


def test_a_desk_badge_or_card_prints_the_choice_label_and_only_marked_answers():
    event = SimpleNamespace(pk=1, custom_form=FORMS["form"])
    row = _answers_of(FORMS["form"], {"team": "Otters", "track": {"option_id": "hw"}, "board": "ESP32", "allergy": "Nuts"})
    tags = {"field:team", "field:track", "field:board", "field:allergy"}
    assert answer_values(event, row, tags) == {"field:team": "Otters", "field:track": "Hardware"}


def test_a_version_two_form_with_no_marked_question_prints_no_answer():
    questions = [{**question, "printable": False} for question in FORMS["form"]["questions"]]
    event = SimpleNamespace(pk=1, custom_form={**FORMS["form"], "questions": questions})
    row = _answers_of(FORMS["form"], {"team": "Otters", "track": {"option_id": "sw"}})
    assert answer_values(event, row, {"field:team", "field:track"}) == {}
    emptied = SimpleNamespace(pk=1, custom_form={**FORMS["form"], "questions": []})
    assert answer_values(emptied, row, {"field:team"}) == {}


def test_a_desk_badge_prints_the_answers_a_version_one_form_stored():
    form = validate_form_schema([{"id": "shirt", "label": "Shirt", "type": "short_text", "options": [], "required": True}])
    row = SimpleNamespace(custom_answers=validate_answers(form, {"shirt": "Small"}))
    assert answer_values(SimpleNamespace(pk=1, custom_form=form), row, {"field:shirt"}) == {"field:shirt": "Small"}


def test_no_fixture_is_left_unproved():
    """Every file the web imports from here must be named by a backend test in this folder."""
    tests = "".join(path.read_text(encoding="utf-8") for path in FIXTURES.parent.glob("test_*.py"))
    assert [path.name for path in FIXTURES.glob("*.json") if json.dumps(path.name) not in tests] == []
