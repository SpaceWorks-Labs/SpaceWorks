"""Correcting the answers of a registration changes only what is sent (api-contract-r2 F3), without a database."""
from types import SimpleNamespace
from uuid import uuid4

import pytest
from django.urls import resolve, reverse
from rest_framework.exceptions import NotFound, ValidationError

from apps.events import services_registration_own as own
from apps.events.programme.answer_merge import carried_answers, kept_ages, stored_ages, with_kept_ages
from apps.events.registration_answers_read import RegistrationAnswersReadSerializer, editable_answers
from apps.events.serializers_staff_tools import RegistrationAnswersSerializer
from apps.forms_schema.submission import FormContextConflict, validate_submission

from . import event_forms
from .schema import answer_problems, as_json, fixture


@pytest.fixture(autouse=True)
def ages_are_collected(settings):
    """The fixtures show a server with encryption on; without it an age question is not offered."""
    settings.PII_ENCRYPTION_ENABLED = True

FORM = event_forms.stored_forms()["form_with_age"]
AGE_ROW = {"id": "age", "label": "Age at the event", "type": "age_at_event", "derivation_id": 51}


def stored_snapshot():
    """What the server keeps for a member who answered everything, their age included."""
    plain = {**FORM, "questions": [q for q in FORM["questions"] if q["type"] != "age_at_event"]}
    snapshot = validate_submission(schema=plain, payload={"answers": {
        "team": "Otters", "track": {"option_id": "hw"}, "board": "ESP32", "school": "Maker College", "allergy": "Nuts"},
        "save_choices": {"institution": False}}).snapshot
    return {**snapshot, "answers": [*snapshot["answers"], AGE_ROW]}


def registration(form=FORM, answers=None):
    return SimpleNamespace(pk=31, event=event_forms.event(form), status="registered", custom_answers=answers or stored_snapshot())


def registration_with(row):
    return SimpleNamespace(pk=31, event=row.event, status=row.status, custom_answers=stored_snapshot())


def edited(body, stored=None):
    """The merge that `prepared_forms.prepare` makes for an edit, with the age row alive."""
    stored = stored or stored_snapshot()
    kept = stored_ages(FORM, stored)
    schema = {**FORM, "questions": [{**q, "required": q.get("required", False) and q["id"] not in kept} for q in FORM["questions"]]}
    result = validate_submission(schema=schema, payload={**body, "save_choices": {"institution": False},
                                 "answers": {**carried_answers(FORM, stored), **body["answers"]}})
    return with_kept_ages(result.snapshot, kept, FORM, result.visible_question_ids)


@pytest.mark.parametrize("who,for_staff", [("member", False), ("staff", True)])
def test_the_form_fixture_is_the_real_answer(who, for_staff):
    answer = as_json(editable_answers(registration(), for_staff=for_staff))
    assert fixture("registration-answers.json")[who] == answer
    assert answer_problems(RegistrationAnswersReadSerializer(), answer) == []


def test_staff_are_told_a_private_answer_exists_and_never_what_it_says():
    answer = editable_answers(registration(), for_staff=True)
    assert "allergy" not in answer["answers"] and answer["stored"] == ["age", "allergy"]
    assert "Nuts" not in str(answer["answers"]) and "derivation" not in str(answer["answers"])
    # An answer recorded as sensitive stays private although the current form no longer marks the question.
    relaxed = {**FORM, "questions": [{**q, "sensitive": False} for q in FORM["questions"]]}
    assert "allergy" not in editable_answers(registration(relaxed), for_staff=True)["answers"]


@pytest.mark.parametrize("who", ["member", "staff"])
def test_the_body_each_screen_sends_changes_only_what_it_names(who):
    body = {**fixture("registration-answer-edits.json")[who], "operation_id": str(uuid4())}
    data = RegistrationAnswersSerializer(data=body, context={"event": event_forms.event(FORM)})
    data.is_valid(raise_exception=True)
    before = {row["id"]: row for row in stored_snapshot()["answers"]}
    after = {row["id"]: row for row in edited(data.validated_data["form_payload"])["answers"]}
    cleared = "allergy" if who == "member" else "school"
    assert after.pop("team")["value"] == "River otters"
    assert after == {key: row for key, row in before.items() if key not in ("team", cleared)}


def test_a_required_answer_cannot_be_cleared_and_an_old_form_is_refused():
    with pytest.raises(ValidationError) as refused:
        edited({"answers": {"team": None}})
    assert "team" in str(refused.value.detail)
    old = {"form": {"schema_version": 2, "form_id": "registration-4", "revision": 1}, "answers": {"team": "New"}}
    with pytest.raises(FormContextConflict) as conflict:
        edited(old)
    assert conflict.value.status_code == 409 and str(conflict.value.detail["code"]) == "form_revision_changed"


def test_answers_of_the_version_one_form_are_carried_to_the_upgraded_one():
    prior = {"version": 1, "answers": [
        {"id": "team", "label": "Team name", "type": "short_text", "value": "Otters"},
        {"id": "track", "label": "Track", "type": "single_choice", "value": "Hardware"},
        {"id": "gone", "label": "Old", "type": "short_text", "value": "x"}]}
    assert carried_answers(FORM, prior) == {"team": "Otters", "track": {"option_id": "hw"}}
    prior["answers"][1]["value"] = "Robotics"  # the option was removed since
    assert carried_answers(FORM, prior) == {"team": "Otters"}


def test_a_new_birth_date_answer_never_keeps_the_old_age():
    form = {**FORM, "questions": [*FORM["questions"], {"id": "born", "type": "date_of_birth", "label": "Born"}]}
    assert kept_ages(form, stored_snapshot(), {"answers": {"born": "2010-05-12"}}, subject=None) == {}


def test_a_hidden_age_drops_out_of_the_new_answers():
    snapshot = {"version": 2, "answers": [{"id": "team", "value": "Otters"}]}
    assert with_kept_ages(snapshot, {"age": AGE_ROW}, FORM, ("team",)) == snapshot


def test_the_member_route_is_the_owners_alone(monkeypatch):
    from apps.events import services_preflight
    from apps.events.models import EventRegistration
    match = resolve(reverse("member-event-registration-answers", args=[9, 31]))
    assert match.url_name == "member-event-registration-answers"
    event = event_forms.event(FORM)
    row = SimpleNamespace(pk=31, member_id=5, event=event)
    monkeypatch.setattr(type(event), "objects", SimpleNamespace(
        select_related=lambda *a: SimpleNamespace(get=lambda **k: event)))
    monkeypatch.setattr(services_preflight, "fresh_actor", lambda actor: actor)
    monkeypatch.setattr(services_preflight, "get_object_or_404", lambda model, **k: row if model is EventRegistration else None)
    with pytest.raises(NotFound):
        services_preflight.preflight(own.edit_own_registration_answers,
                                     {"registration": row, "actor": SimpleNamespace(pk=6)}, event)


@pytest.mark.parametrize("status,hours,allowed", [
    ("registered", -1, True), ("pending_approval", -1, True), ("waitlisted", -1, True),
    ("cancelled", -1, False), ("attended", -1, False), ("registered", 1, False)])
def test_a_member_corrects_answers_until_the_event_starts(status, hours, allowed):
    from datetime import timedelta
    row = SimpleNamespace(status=status, event=event_forms.event(FORM))
    assert own.may_edit_answers(row, now=event_forms.START + timedelta(hours=hours)) is allowed
    # Staff read the answers and approved them (api-contract-r3 F1): from then on only staff correct them.
    row.event.registration_requires_approval = True
    assert own.may_edit_answers(row, now=event_forms.START + timedelta(hours=hours)) is (allowed and status == "pending_approval")
    assert editable_answers(registration_with(row), for_staff=False)["closed_by_approval"] is (status in ("registered", "waitlisted"))
    row.event.registration_requires_approval, row.event.custom_form = False, None
    assert own.may_edit_answers(row, now=event_forms.START - timedelta(hours=1)) is False
