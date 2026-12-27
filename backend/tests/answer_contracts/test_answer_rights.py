"""Staff cannot test a guess of an answer they do not see (api-contract-r3 F2)."""
from unittest.mock import create_autospec
from types import SimpleNamespace
from uuid import uuid4

import pytest
from rest_framework.exceptions import ValidationError

from apps.events import services_registration_preparation as preparation
from apps.events.views_staff_tools import EventRegistrationAnswersView
from apps.forms_schema.submission import validate_submission

from . import event_forms
from .test_answer_edits import FORM, stored_snapshot

BORN = {"id": "born", "type": "date_of_birth", "label": "Date of birth", "required": False}
WITH_BIRTH = {**FORM, "questions": [*FORM["questions"], BORN]}


@pytest.fixture
def staff_edit(monkeypatch):
    """The staff edit up to the point where stored answers would be read, and what it writes to the audit log."""
    from apps.events import services_capabilities, services_core, services_preflight, services_registration_receipts
    from apps.events.programme import prepared_forms
    audits = []
    monkeypatch.setattr(services_preflight, "preflight", lambda *a, **k: None)
    monkeypatch.setattr(services_capabilities, "admit_capabilities", create_autospec(services_capabilities.admit_capabilities, return_value=None))
    monkeypatch.setattr(services_registration_receipts, "find_receipt", lambda *a, **k: None)
    monkeypatch.setattr(services_core, "_audit", lambda event, actor, action, target, meta=None: audits.append(action))

    def reached(**kwargs):
        raise AssertionError("the stored answers were read")
    monkeypatch.setattr(prepared_forms, "prepare", reached)

    def edit_registration_answers(registration, *, actor, custom_answers=None, form_payload=None, operation_id=None):
        raise AssertionError("the edit was saved")

    def send(form, answers):
        event = event_forms.event(form)
        row = SimpleNamespace(pk=31, event=event, member=SimpleNamespace(pk=5), custom_answers=stored_snapshot())
        return preparation.ordinary_form(edit_registration_answers)(
            row, actor=SimpleNamespace(pk=8), form_payload={"operation_id": str(uuid4()), "answers": answers})
    return send, audits


def test_a_right_and_a_wrong_birth_date_get_the_same_refusal(staff_edit):
    send, audits = staff_edit
    codes = []
    for guess in ("2004-05-12", "1999-01-01"):
        with pytest.raises(ValidationError) as refused:
            send(WITH_BIRTH, {"born": guess})
        codes.append(str(refused.value.detail))
    assert codes[0] == codes[1] and "owner_consent_required" in codes[0]
    assert audits == ["event.registration.birth_date_refused"] * 2


def test_a_hidden_answer_is_not_compared_with_the_one_staff_send():
    from apps.events.answer_disclosure import hidden_answers, hidden_births
    questions = [{"id": "school", "type": "short_text", "label": "School", "required": False, "profile_field_key": "institution"},
                 {"id": "private_school", "type": "short_text", "label": "School (private)", "required": False,
                  "profile_field_key": "institution", "sensitive": True}]
    schema = {"schema_version": 2, "form_id": "registration-4", "revision": 1, "questions": questions}
    stored = {"version": 2, "form_id": "registration-4", "form_revision": 1, "answers": [
        {"id": "private_school", "label": "School (private)", "type": "short_text", "value": "Hidden", "sensitive": True}]}
    event = event_forms.event(schema)
    unseen = hidden_answers(event, stored)
    assert unseen == {"private_school"} and hidden_births(event, stored) == set()

    def save(guess):
        return validate_submission(schema=schema, uncompared=unseen, payload={
            "answers": {"school": guess, "private_school": "Hidden"}, "save_choices": {"institution": False}})
    assert [row["value"] for row in save("Wrong").snapshot["answers"]] == ["Wrong", "Hidden"]
    assert [row["value"] for row in save("Hidden").snapshot["answers"]] == ["Hidden", "Hidden"]


def test_a_plain_birth_date_stays_correctable_and_corrections_are_limited():
    from apps.events.answer_disclosure import hidden_births
    from apps.events.throttles import StaffAnswerChangeThrottle
    plain = {**FORM, "questions": [*(q for q in FORM["questions"] if q["type"] != "age_at_event"), BORN]}
    empty = {"version": 2, "form_id": plain["form_id"], "form_revision": plain["revision"], "answers": []}
    assert hidden_births(event_forms.event(plain), empty) == set()
    assert hidden_births(event_forms.event(WITH_BIRTH), stored_snapshot()) == {"born"}
    assert StaffAnswerChangeThrottle in EventRegistrationAnswersView.throttle_classes
