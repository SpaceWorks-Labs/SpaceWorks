"""screens-07 r2 F4: every refusal a person filling in a form can meet goes through the catalogue, in plain words."""
import pytest
from django.utils import translation

from apps.forms_schema import answers_v2, file_values, itinerary_values, money_values, profile_fields, submission, types_extra
from apps.forms_schema.profile_fields import ProfileValueError

MODULES = (answers_v2, file_values, itinerary_values, money_values, profile_fields, submission, types_extra)
OPTIONS = [{"id": "a", "label": "A"}, {"id": "b", "label": "B"}, {"id": "c", "label": "C"}]
GRID = {"rows": [{"id": "r", "label": "R"}], "columns": [{"id": "x", "label": "X"}], "require_each_row": True}


def q(kind, bounds=None, **extra):
    return {"id": "q", "type": kind, "bounds": bounds or {}, **extra}


CASES = [
    (q("short_text"), 7, "Enter text."),
    (q("short_text", {"max_length": 3}), "long", "Use at most 3 characters."),
    (q("short_text", {"min_length": 5}), "abc", "Use at least 5 characters."),
    (q("short_text", pattern="[0-9]+"), "abc", "This answer does not match the required format."),
    (q("email"), "nope", "Enter a valid email address, like name@example.com."),
    (q("phone"), "12", "Enter a valid phone."),
    (q("url"), "http://x.test", "Enter a full link that starts with https://, without a password in it."),
    (q("number"), "many", "Enter a number."),
    (q("number", {"min": 1, "max": 5}), 9, "Enter a number between 1 and 5."),
    (q("number", {"max": 5}), 9, "Enter a number up to 5."),
    (q("number", {"min": 1}), 0, "Enter a number from 1 upwards."),
    (q("date"), "31.12.2026", "Use a date like 2026-12-31."),
    (q("date"), "2026-02-31", "Enter a valid calendar date."),
    (q("date_of_birth"), "2999-01-01", "Date of birth cannot be in the future."),
    (q("yes_no"), "yes", "Answer yes or no."),
    (q("single_choice", options=OPTIONS), {"option_id": "z"}, "Choose from the listed options, each one only once."),
    (q("multi_choice", {"min_selections": 1, "max_selections": 2}, options=OPTIONS), {"option_ids": ["a", "b", "c"]},
     "Choose between 1 and 2 options."),
    (q("multi_choice", {"max_selections": 1}, options=OPTIONS), {"option_ids": ["a", "b"]}, "Choose at most 1 option."),
    (q("multi_choice", {"min_selections": 2, "max_selections": 2}, options=OPTIONS), {"option_ids": ["a"]}, "Choose exactly 2 options."),
    (q("linear_scale", scale={"min": 1, "max": 5}), 9, "Choose a value on the scale."),
    (q("time"), "2pm", "Use a time like 14:30."),
    (q("signature"), {}, "Agree and type your full name to sign."),
    (q("grid_single", grid=GRID), {"r": "z"}, "Choose from the listed answers, each one only once."),
    (q("file", file={"max_files": 2}), [1, 2, 3], "Add at most 2 files."),
    (q("itinerary", itinerary={"modes": ["rail"]}), {"mode": "air"}, "Choose how you travel."),
    (q("money", money={"currencies": ["EUR"], "min_minor": 0, "max_minor": 100}), {"amount_minor": 1, "currency": "USD"},
     "Choose a currency from the list."),
]


@pytest.fixture
def marked(monkeypatch):
    """A stand-in catalogue: whatever goes through it comes back with a mark."""
    for module in MODULES:
        monkeypatch.setattr(module, "gettext", lambda text: f"[de] {text}")
        if hasattr(module, "ngettext"):
            monkeypatch.setattr(module, "ngettext", lambda one, many, count: f"[de] {one if count == 1 else many}")


@pytest.mark.parametrize("question, value, words", CASES, ids=[f"{case[0]['type']}-{case[2][:24]}" for case in CASES])
def test_each_refusal_is_translated_and_plain(marked, question, value, words):
    with pytest.raises(ProfileValueError) as refused:
        answers_v2.normalize_answer(question, value)
    assert str(refused.value) == f"[de] {words}"


@pytest.mark.parametrize("question, value, fields", [
    (q("money", money={"currencies": ["EUR"], "min_minor": 100, "max_minor": 5000}), {"amount_minor": 1, "currency": "EUR"},
     {"amount_minor": ["[de] Enter an amount between 1.00 EUR and 50.00 EUR."]}),
    (q("itinerary", itinerary={"modes": ["rail"]}),
     {"mode": "rail", "depart_at": "2026-12-24T10:00:00Z", "arrive_at": "2026-12-24T09:00:00Z"},
     {"arrive_at": ["[de] Arrival cannot be before departure."]}),
    (q("emergency_contact"), {"name": "Pat", "relationship": ""}, {"phone": ["[de] This field is required."]}),
], ids=["money", "itinerary", "contact"])
def test_the_parts_of_an_answer_are_translated_too(marked, question, value, fields):
    with pytest.raises(ProfileValueError) as refused:
        answers_v2.normalize_answer(question, value)
    assert refused.value.fields == fields


def test_a_missing_answer_is_translated(marked):
    from rest_framework.exceptions import ValidationError
    from tests.forms_schema.test_wp3_cells_cx9 import q2, v2
    with pytest.raises(ValidationError) as refused:
        submission.validate_submission(schema=v2([q2("a", required=True)]), payload={"answers": {}})
    assert [str(text) for text in refused.value.detail["fields"]["a"]] == ["[de] This question is required."]


def test_the_catalogue_is_asked_in_the_readers_language():
    seen = []
    with pytest.MonkeyPatch.context() as patch, translation.override("de"):
        patch.setattr(answers_v2, "gettext", lambda text: seen.append(translation.get_language()) or text)
        with pytest.raises(ProfileValueError):
            answers_v2.normalize_answer(q("yes_no"), "yes")
    assert seen == ["de"]
