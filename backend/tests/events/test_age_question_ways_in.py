"""With encryption off (the default) no way in stores a new age question; earlier forms stay usable (review AC1)."""
import ast
from pathlib import Path

import pytest
from django.core.exceptions import ValidationError as SchemaError
from rest_framework.exceptions import ValidationError

from apps.bookings.services_spaces import _canonical_form as booking_space_form
from apps.events.programme.admission_forms import AdmissionForms
from apps.events.programme.forms import _schema as editor_form
from apps.events.programme.role_forms import RoleForms
from apps.events.services_core import _canonical_form as event_form
from apps.events.services_series_templates import _written_form as series_form
from apps.forms_schema.collectable import collectable_form
from apps.forms_schema.validation import validate_form_schema
from tests.answer_contracts.event_forms import AGE, FORM

PLAIN = {**FORM, "questions": [q for q in FORM["questions"] if q["type"] != "age_at_event"]}
AGED = {**PLAIN, "questions": [*PLAIN["questions"], AGE]}
STORED = validate_form_schema(AGED)

WAYS_IN = {
    "event create and edit": lambda raw, stored: event_form(raw, stored=stored),
    "event series": lambda raw, stored: series_form(raw, stored=stored),
    "application settings": lambda raw, stored: AdmissionForms().validate_schema(raw, stored=stored),
    "role posting": lambda raw, stored: RoleForms().validate_schema(schema=raw, stored=stored),
    "booking space": lambda raw, stored: booking_space_form(raw, stored=stored),
}


@pytest.fixture(autouse=True)
def no_encryption(settings):
    settings.PII_ENCRYPTION_ENABLED = False


@pytest.mark.parametrize("way", WAYS_IN.values(), ids=WAYS_IN.keys())
def test_a_new_age_question_is_refused_and_an_unchanged_earlier_form_passes(way):
    with pytest.raises((ValidationError, SchemaError), match="protected-data encryption"):
        way(AGED, None)
    assert way(STORED, STORED) == STORED
    assert way(PLAIN, STORED)["questions"]


def test_the_programme_form_editor_refuses_it():
    with pytest.raises(ValidationError, match="protected-data encryption"):
        editor_form(AGED)


def test_a_heading_above_the_left_out_question_does_not_break_the_offered_form():
    last = PLAIN["questions"][-1]
    stored = validate_form_schema({**PLAIN, "questions": [*PLAIN["questions"][:-1], AGE, last], "sections": [
        {"id": "about", "before": AGE["id"], "heading": "About you"}]})
    offered = validate_form_schema(collectable_form(stored))
    assert [s["before"] for s in offered["sections"]] == [last["id"]]

    at_end = validate_form_schema({**AGED, "sections": [{"id": "about", "before": AGE["id"], "heading": "About you"}]})
    assert validate_form_schema(collectable_form(at_end))["sections"] == []


#: Files that may validate a form without the save check, each with why.
READERS = {
    "forms_schema/collectable.py": "the save check itself",
    "forms_schema/validation.py": "the validator and the model validators",
    "forms_schema/legacy.py": "version 1 forms have no age type",
    "forms_schema/serializers.py": "request shape; the services write through saved_form",
    "events/services_series_templates.py": "`_validate` rereads the stored form on every series edit",
    "events/programme/answer_projection.py": "reads stored answers",
    "events/contracts/prefill_registration.py": "reads a stored form",
    "events/feedback_validation.py": "feedback forms have no age type",
    "events/judging/serializers.py": "score sheets, no registration",
    "forms_quiz/services_quiz.py": "quizzes refuse age questions",
    "forms_quiz/views_staff.py": "quizzes refuse age questions",
}


def test_a_new_writer_cannot_skip_the_check():
    apps = Path(__file__).resolve().parents[2] / "apps"
    found = set()
    for path in apps.rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf8"))):
            if isinstance(node, ast.Call) and getattr(node.func, "id", "") == "validate_form_schema":
                found.add(path.relative_to(apps).as_posix())
    assert found - set(READERS) == set(), "Write forms through forms_schema.collectable.saved_form."
