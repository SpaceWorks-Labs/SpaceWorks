"""The readable export names a private answer; the moving archive and the backup keep it (api-contract-r5 F1)."""
import json
from pathlib import Path

import pytest

from apps.data_export import archive
from apps.data_export.datasets import DATASETS
from apps.data_export.types import Emitted, Fidelity
from apps.events.models import EventRegistration
from apps.forms_schema.validation import validate_form_schema
from tests.answer_contracts import event_forms

pytestmark = pytest.mark.area_data_export
QUESTIONS = [
    {"id": "allergy", "type": "multi_choice", "label": "Allergies", "required": False, "sensitive": True,
     "options": [{"id": "nuts", "label": "Nuts"}]},
    {"id": "wheelchair", "type": "yes_no", "label": "Wheelchair", "required": False, "sensitive": True},
    {"id": "born", "type": "date", "label": "Born", "required": False, "sensitive": True},
    {"id": "track", "type": "single_choice", "label": "Track", "required": False,
     "options": [{"id": "hw", "label": "Hardware"}, {"id": "else", "label": "Other", "other": True}]},
]
FORM = validate_form_schema({"schema_version": 2, "form_id": "registration-4", "revision": 2, "questions": QUESTIONS})


def snapshot():
    from apps.forms_schema.validation import validate_answers
    return validate_answers(FORM, {"allergy": {"option_ids": ["nuts"]}, "wheelchair": True, "born": "2014-05-06",
                                   "track": {"option_id": "else", "text": "My own words"}})


def dataset(model, fidelity):
    return next(item for item in DATASETS.values() if item.model == model and item.fidelity is fidelity)


def exported(model, source, value, *, row=None, fidelity=Fidelity.REDACTED):
    column = next(item for item in dataset(model, fidelity).columns if item.sources[0] == source)
    return archive.transform_value(model, source, column.disposition, value, row=row)


@pytest.mark.parametrize("model,source", [
    ("bookings.Booking", "custom_answers"), ("makerspaces.MembershipRequest", "application_answers")])
def test_a_private_answer_of_any_type_is_named_and_never_quoted(model, source):
    stored = json.dumps(snapshot()) if source == "application_answers" else snapshot()
    written = exported(model, source, stored)
    rows = {row["label"]: row for row in written["answers"]}
    for label in ("Allergies", "Wheelchair", "Born"):
        assert rows[label]["value"] == "[REDACTED_PRIVATE_ANSWER]" and "display_labels" not in rows[label]
    for private in ("nuts", "Nuts", "2014-05-06", "My own words"):
        assert private not in json.dumps(written), private


def test_a_shared_choice_keeps_its_words_but_not_what_was_typed_beside_it():
    shared = {"answers": [
        {"id": "t", "type": "single_choice", "value": {"option_id": "hw"}, "display_labels": ["Hardware"]},
        {"id": "g", "type": "grid_single", "value": {"row": "col"}, "display_labels": ["Row: Column"]}]}
    plain, grid = archive.redact_custom_answers(shared)["answers"]
    assert plain == shared["answers"][0]
    assert grid == {"id": "g", "type": "grid_single", "value": "[REDACTED_UNKNOWN_TYPE]"}
    assert shared["answers"][1]["display_labels"] == ["Row: Column"]  # the stored answer is not touched


def test_a_question_made_private_later_is_private_in_the_export_too():
    event = event_forms.event(FORM)
    row = EventRegistration(pk=31, event=event, custom_answers=snapshot())
    assert exported("events.EventRegistration", "custom_answers", row.custom_answers, row=row)["answers"][3]["value"] == {
        "option_id": "else", "text": "[REDACTED_FREE_TEXT]"}
    closed = [{**q, "sensitive": True} if q["id"] == "track" else q for q in QUESTIONS]
    event.custom_form = validate_form_schema({**FORM, "questions": closed})
    track = exported("events.EventRegistration", "custom_answers", row.custom_answers, row=row)["answers"][3]
    assert track["label"] == "Track" and track["value"] == "[REDACTED_PRIVATE_ANSWER]" and "display_labels" not in track


@pytest.mark.parametrize("model,source", [
    ("bookings.Booking", "custom_answers"), ("events.EventRegistration", "custom_answers"),
    ("makerspaces.MembershipRequest", "application_answers"), ("member_answers.MemberAnswer", "value")])
def test_the_archive_a_space_moves_with_keeps_every_answer(model, source):
    column = next(item for item in dataset(model, Fidelity.PORTABLE).columns if item.sources[0] == source)
    assert isinstance(column.disposition, Emitted)
    assert exported(model, source, snapshot(), fidelity=Fidelity.PORTABLE) == snapshot()


def test_the_backup_is_a_database_dump_and_never_uses_the_readable_projection():
    import apps.backup
    code = "".join(path.read_text(encoding="utf-8") for path in Path(apps.backup.__file__).parent.rglob("*.py"))
    assert '"pg_dump"' in code
    for name in ("redact_custom_answers", "answer_redaction", "data_export.archive"):
        assert name not in code, name
