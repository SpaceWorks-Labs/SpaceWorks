"""Bookings and membership applications follow the rule of a registration (api-contract-r4 F1): lists, exports and
staff replies name a private answer, finance opens one record at a time, each look is audited. No database."""
import json
from contextlib import nullcontext
from datetime import timedelta
from types import SimpleNamespace
from uuid import UUID

import pytest

from apps.admin_api import views_member_request_answers as application_view
from apps.admin_api.serializers_member_memberships import MembershipRequestSerializer
from apps.bookings import answer_disclosure as bookings
from apps.bookings import views_booking_private_answers as booking_view
from apps.bookings.models import BookableSpace, Booking
from apps.bookings.serializers_reservation import BookingAdminSerializer
from apps.data_export import archive
from apps.data_export.types import Redacted
from apps.forms_schema.validation import validate_answers, validate_form_schema
from apps.makerspaces import membership_answer_disclosure as applications
from apps.makerspaces.models import Makerspace, MembershipRequest

from .event_forms import START
from .schema import answer_problems, as_json, fixture

QUESTIONS = [
    {"id": "purpose", "type": "short_text", "label": "Purpose", "required": True},
    {"id": "access", "type": "multi_choice", "label": "Access needs", "required": True, "sensitive": True,
     "options": [{"id": "ramp", "label": "Ramp"}, {"id": "quiet", "label": "Quiet room"}]},
    {"id": "rating", "type": "short_text", "label": "Note for reviewers", "required": False,
     "disclosure": {"organizer": False, "reviewer": False, "judge": False}},
]
FORM = validate_form_schema({"schema_version": 2, "form_id": "room-3", "revision": 1, "questions": QUESTIONS})
GIVEN = {"purpose": "Build a chair", "access": {"option_ids": ["ramp"]}, "rating": "Hidden words"}
CV = {"id": "cv", "label": "CV", "type": "file", "sensitive": True, "value": [{"asset_id": 5, "name": "cv.pdf"}]}
PRIVATE_WORDS = ("ramp", "Ramp", "Hidden words")


def _space():
    return Makerspace(pk=9, name="Host Lab", slug="host-lab", enabled_modules=["bookings", "membership"], enabled_features=[])


def booking(form=FORM, answers=None):
    room = BookableSpace(pk=3, makerspace=_space(), name="Room", custom_form=form)
    row = Booking(pk=12, public_token=UUID(int=12), space=room, member_id=5, name="Asha", email="asha@example.test",
                  starts_at=START, ends_at=START + timedelta(hours=1), status="confirmed", created_at=START,
                  custom_answers=answers or bookings.stored_form_answers(FORM, GIVEN))
    row._prefetched_objects_cache = {"departure_events": [], "issues": []}
    row._state.fields_cache["organization_link"] = None
    return row


def application():
    snapshot = validate_answers(FORM, GIVEN)
    row = MembershipRequest(pk=21, makerspace=_space(), kind="request", state="requested", created_at=START,
                            application_schema=FORM, application_answers=json.dumps(
                                {**snapshot, "answers": [*snapshot["answers"], CV]}))
    row._prefetched_objects_cache = {"vouches": []}
    return row


FORMS = {(9, None): FORM}


@pytest.fixture(autouse=True)
def form_of_today(monkeypatch):
    monkeypatch.setattr(applications, "_form_today", lambda row, memo: FORM)


def booking_row(can_read):
    return as_json(BookingAdminSerializer(booking(), context={"reads_private_answers": can_read}).data)


def application_row(can_read):
    return as_json(MembershipRequestSerializer(application(), context={
        "reads_private_answers": can_read, "application_forms": dict(FORMS)}).data)


def built():
    return {"booking": {"finance_row": booking_row(True), "staff_row": booking_row(False), "form": as_json(FORM), "detail": as_json(
                booking_view.BookingPrivateAnswersSerializer(
                    {"booking_id": 12, "answers": bookings.sensitive_answers(booking())}).data)},
            "application": {"finance_row": application_row(True), "staff_row": application_row(False), "detail": as_json(
                application_view.MembershipRequestPrivateAnswersSerializer(
                    {"request_id": 21, "answers": applications.sensitive_answers(application())}).data)}}


def test_the_fixture_the_web_tests_use_is_the_real_answer():
    saved = fixture("private-answers-elsewhere.json")
    assert saved == built()
    assert answer_problems(BookingAdminSerializer(), saved["booking"]["finance_row"]) == []
    assert answer_problems(booking_view.BookingPrivateAnswersSerializer(), saved["booking"]["detail"]) == []
    assert answer_problems(MembershipRequestSerializer(), saved["application"]["finance_row"]) == []
    assert answer_problems(application_view.MembershipRequestPrivateAnswersSerializer(), saved["application"]["detail"]) == []


@pytest.mark.parametrize("row,answers", [(booking_row, "custom_answers"), (application_row, "application_answers")])
def test_a_list_names_private_answers_and_never_quotes_them(row, answers):
    shown = row(False)
    by_id = {item["id"]: item for item in shown[answers]["answers"]}
    assert by_id["purpose"]["value"] == "Build a chair" and "shared" not in by_id["purpose"]
    assert by_id["access"] == {"id": "access", "label": "Access needs", "type": "multi_choice", "withheld": True, "sensitive": True}
    assert by_id["rating"] == {"id": "rating", "label": "Note for reviewers", "type": "short_text", "withheld": True}
    assert not any(word in json.dumps(shown) for word in PRIVATE_WORDS)
    assert shown["private_answers"] == "stored" and row(True)["private_answers"] == "readable"


def test_the_reviewing_team_still_opens_a_file_and_finance_reads_the_rest():
    assert application_row(False)["application_answers"]["answers"][-1] == CV
    for answers in (applications.sensitive_answers(application()), bookings.sensitive_answers(booking())):
        assert [(item["id"], item["display_labels"]) for item in answers] == [("access", ["Ramp"])]


@pytest.mark.parametrize("model,source,row", [
    ("bookings.Booking", "custom_answers", booking), ("makerspaces.MembershipRequest", "application_answers", application)])
def test_the_exports_name_them_too(model, source, row):
    record = row()
    written = json.dumps(archive.transform_value(model, source, Redacted("custom_answers_redacted"), getattr(record, source), row=record))
    assert "Access needs" in written and "Note for reviewers" in written
    assert not any(word in written for word in PRIVATE_WORDS)


def test_the_bookings_report_names_them(monkeypatch):
    from apps.operations import reports_booking_exports as reports
    monkeypatch.setattr(reports, "_reservations", lambda *args: [booking()])
    written = str(reports.build_answers(9, subject_kind="space", subject_id=3).records)
    assert "Access needs" in written and not any(word in written for word in PRIVATE_WORDS)


def test_a_question_made_private_later_closes_and_one_made_public_later_stays_closed():
    opened = {**FORM, "revision": 2, "questions": [
        {**q, "sensitive": q["id"] == "purpose", "disclosure": {"organizer": True, "reviewer": False, "judge": False}}
        for q in FORM["questions"]]}
    assert all(item["withheld"] for item in bookings.listed_answers(booking(opened))["answers"])
    without = {**FORM, "questions": [q for q in FORM["questions"] if q["id"] == "purpose"]}
    assert not any(word in str(bookings.listed_answers(booking(without))) for word in PRIVATE_WORDS)


def test_staff_correct_what_they_see_and_a_private_answer_stays():
    edited = bookings.edited_answers(FORM, booking(), {"purpose": "Build a desk"})
    rows = {item["id"]: item for item in edited["answers"]}
    assert rows["purpose"]["value"] == "Build a desk"
    assert rows["access"]["value"] == {"option_ids": ["ramp"]} and rows["access"]["sensitive"] is True
    assert rows["rating"]["value"] == "Hidden words" and rows["rating"]["shared"] is False
    with pytest.raises(Exception) as refused:  # a required private answer cannot be cleared
        bookings.edited_answers(FORM, booking(), {"purpose": "Build a desk", "access": None})
    assert not isinstance(refused.value, (KeyError, TypeError)) and "ramp" not in str(refused.value)


def test_an_answer_of_the_first_form_version_passes_unchanged():
    old = {"version": 1, "answers": [{"id": "purpose", "label": "Purpose", "type": "short_text", "value": "Chair"}]}
    assert bookings.listed_answers(booking([], old)) is old


@pytest.mark.parametrize("view,call,row,action,scope", [
    (booking_view, booking_view.BookingPrivateAnswersView, booking, "booking.private_answers_viewed", "require_user_in_scope"),
    (application_view, application_view.AdminRequestPrivateAnswersView, application, "membership.private_answers_viewed",
     "require_request_in_scope")])
def test_each_look_passes_every_gate_and_is_audited_without_the_text(monkeypatch, view, call, row, action, scope):
    calls, gate = [], "require_module" if view is booking_view else "require_module_for_request"
    monkeypatch.setattr(view, "get_object_or_404", lambda *args, **kwargs: row())
    monkeypatch.setattr(view, "makerspace_write_boundary", lambda *args, **kwargs: nullcontext())
    for name in ("authorize", "assert_write_allowed", gate, scope, "require_pii_access"):
        monkeypatch.setattr(view, name, lambda *args, _name=name, **kwargs: calls.append(_name))
    monkeypatch.setattr(view, "record", lambda actor, key, **kwargs: calls.append((key, kwargs["meta"])))
    answer = call().get(SimpleNamespace(user=SimpleNamespace(pk=8)), 1).data
    assert [item["id"] for item in answer["answers"]] == ["access"]
    assert calls == ["authorize", "assert_write_allowed", gate, scope, "require_pii_access", (action, {"count": 1})]
