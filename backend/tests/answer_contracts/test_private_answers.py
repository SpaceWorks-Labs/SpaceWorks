"""A list says THAT a sensitive answer exists; finance staff read it one registration at a time (decision 2329)."""
from contextlib import nullcontext
from types import SimpleNamespace

import pytest

from apps.events import views_registration_private_answers as view
from apps.events.answer_disclosure import listed_answers, sensitive_answers
from apps.events.models import EventRegistration
from apps.events.serializers_registration_admin import EventRegistrationAdminSerializer

from . import event_forms
from .schema import answer_problems, as_json, fixture
from .test_answer_edits import FORM, stored_snapshot


def registration(form=FORM, snapshot=None):
    row = EventRegistration(pk=31, event=event_forms.event(form), name="Asha", email="asha@example.test", phone="",
                            status="registered", created_at=event_forms.START, member_id=5,
                            custom_answers=snapshot or stored_snapshot())
    row._state.fields_cache.update(attendance_reply=None, registered_via_makerspace=None)
    return row


def listed_row(can_read):
    context = {"reads_private_answers": can_read}
    return as_json(EventRegistrationAdminSerializer(registration(), context=context).data)


def detail():
    return as_json(view.RegistrationPrivateAnswersSerializer(
        {"registration_id": 31, "answers": sensitive_answers(event_forms.event(FORM), stored_snapshot())}).data)


def built():
    return {"finance_row": listed_row(True), "organiser_row": listed_row(False), "detail": detail()}


def test_the_fixture_the_web_tests_use_is_the_real_answer():
    saved = fixture("registration-private-answers.json")
    assert saved == built()
    assert answer_problems(EventRegistrationAdminSerializer(), saved["finance_row"]) == []
    assert answer_problems(view.RegistrationPrivateAnswersSerializer(), saved["detail"]) == []


def test_a_list_row_names_the_private_answers_and_never_quotes_them():
    row = listed_row(can_read=False)
    answers = {item["id"]: item for item in row["custom_answers"]["answers"]}
    assert answers["allergy"] == {"id": "allergy", "label": "Allergies", "type": "short_text",
                                  "withheld": True, "sensitive": True}
    assert answers["age"] == {"id": "age", "label": "Age at the event", "type": "age_at_event", "withheld": True}
    assert answers["team"]["value"] == "Otters" and "Nuts" not in str(row)
    assert row["private_answers"] == "stored" and listed_row(can_read=True)["private_answers"] == "readable"


def test_the_export_names_them_too(monkeypatch):
    from apps.operations import reports_event_exports as exports

    class Rows(list):
        filter = select_related = order_by = lambda self, *args, **kwargs: self
    row = registration()
    monkeypatch.setattr(exports, "EventRegistration", SimpleNamespace(objects=Rows([row])))
    written = str(exports.build_registrations(9, subject_kind="event", subject_id=4).records)
    assert "Allergies" in written and "withheld" in written and "Otters" in written
    assert "Nuts" not in written and "derivation_id" not in written


def test_an_answer_not_shared_with_organisers_is_withheld_but_is_not_a_finance_matter():
    form = {**FORM, "questions": [{**q, "disclosure": {"organizer": False, "reviewer": False, "judge": False}}
                                  if q["id"] == "school" else q for q in FORM["questions"]]}
    event, snapshot = event_forms.event(form), stored_snapshot()
    school = next(row for row in listed_answers(event, snapshot)["answers"] if row["id"] == "school")
    assert school["withheld"] is True and "sensitive" not in school and "value" not in school
    assert [row["id"] for row in sensitive_answers(event, snapshot)] == ["allergy"]


def test_an_answer_whose_question_cannot_be_found_stays_private(monkeypatch):
    from apps.events.programme.form_models import EventFormRevision
    history = {**FORM, "revision": FORM["revision"] - 1}
    found = []
    monkeypatch.setattr(EventFormRevision, "objects", SimpleNamespace(
        filter=lambda **kwargs: SimpleNamespace(values_list=lambda *a, **k: found)))
    live = event_forms.event({**FORM, "revision": FORM["revision"] + 1,
                              "questions": [q for q in FORM["questions"] if q["id"] != "team"]})
    snapshot = {**stored_snapshot(), "form_revision": history["revision"]}

    def team():
        return next(row for row in listed_answers(live, snapshot)["answers"] if row["id"] == "team")
    assert team() == {"id": "team", "label": "Team name", "type": "short_text", "withheld": True}
    found.append(history)  # a removed question is judged as it last stood
    assert team()["value"] == "Otters"


def test_version_one_answers_pass_unchanged():
    old = {"version": 1, "answers": [{"id": "team", "label": "Team", "type": "short_text", "value": "Otters"}]}
    assert listed_answers(event_forms.event(FORM), old) is old and listed_answers(event_forms.event(FORM), None) is None


@pytest.fixture
def looked(monkeypatch):
    calls = []
    row = registration()
    monkeypatch.setattr(view, "get_object_or_404", lambda *args, **kwargs: row)
    monkeypatch.setattr(view, "makerspace_write_boundary", lambda *args, **kwargs: nullcontext())
    for name in ("authorize", "assert_write_allowed", "require_module", "require_user_in_scope", "require_pii_access",
                 "admit_finance_read"):
        monkeypatch.setattr(view, name, lambda *args, _name=name, **kwargs: calls.append(_name))
    monkeypatch.setattr(view, "record", lambda actor, action, **kwargs: calls.append((action, kwargs["meta"])))
    return calls


def test_each_look_passes_every_gate_and_is_audited_without_the_text(looked):
    request = SimpleNamespace(user=SimpleNamespace(pk=8))
    answer = view.EventRegistrationPrivateAnswersView().get(request, 31).data
    assert as_json(answer) == fixture("registration-private-answers.json")["detail"]
    assert looked == ["authorize", "assert_write_allowed", "require_module", "require_user_in_scope",
                      "require_pii_access", "admit_finance_read",
                      ("event.registration.private_answers_viewed", {"event_id": 4, "count": 1})]


def test_the_reply_to_a_staff_edit_names_private_answers_only(monkeypatch):
    from apps.events import views_staff_tools as tools
    monkeypatch.setattr(tools, "_manageable_registration", lambda *args: registration())
    gates = []
    monkeypatch.setattr(tools, "require_pii_access", lambda user, space: gates.append(space))
    monkeypatch.setattr(tools, "edit_registration_answers", lambda row, **kwargs: row)
    monkeypatch.setattr(tools.rbac, "can", lambda *args: False)
    body = {**fixture("registration-answer-edits.json")["staff"], "operation_id": "7f2c1d1e-7f4c-4f0e-9d0a-2f1f0c1b2a3d"}
    reply = tools.EventRegistrationAnswersView().patch(SimpleNamespace(user=SimpleNamespace(pk=8), data=body), 31).data
    assert gates == [9] and "Nuts" not in str(reply) and reply["private_answers"] == "stored"
