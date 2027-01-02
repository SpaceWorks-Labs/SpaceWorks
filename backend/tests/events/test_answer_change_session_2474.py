"""Decision 2474: staff change ordinary answers on their own phone, a private answer only in the browser."""
import pytest
from django.urls import reverse

from apps.events.models import Event
from apps.events.programme.form_models import EventFormRevision
from tests.answer_contracts.event_forms import FORM
from tests.api_r2.session_clients import phone_client, staff_client
from tests.events.checkin_helpers import client_for, make_staff
from tests.events.test_registration_answer_edit_v2 import _body, _edits, _values, encryption_on, world  # noqa: F401

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_events]
REFUSED = (403, "full_session_required")


@pytest.fixture
def desk(world):  # noqa: F811
    space, event, _member, row = world
    staff = make_staff(space, "answers-session")
    return space, event, row, staff, reverse("admin-event-registration-answers", args=[row.pk])


def pair(answer):
    return answer.status_code, answer.data.get("code")


def reform(event, change):
    """The event's form with its questions changed, as the next save would store them."""
    form = {**event.custom_form, "questions": [change({**question}) for question in event.custom_form["questions"]]}
    Event.objects.filter(pk=event.pk).update(custom_form=form)


def test_an_ordinary_answer_changes_on_the_phone_and_the_private_one_stays(desk):
    space, _event, row, staff, url = desk
    saved = phone_client(staff, space).patch(url, _body({"team": "River otters"}), format="json")
    assert saved.status_code == 200, saved.data
    after = _values(row)
    assert (after["team"]["value"], after["allergy"]["value"]) == ("River otters", "Nuts")


@pytest.mark.parametrize("sent", ["Milk", "Nuts", None])
def test_the_refusal_reads_the_same_whether_an_answer_is_stored_or_right(desk, sent):
    space, event, row, staff, url = desk
    phone, before = phone_client(staff, space), _values(row)
    stored = phone.patch(url, _body({"allergy": sent, "team": "New"}), format="json")
    answers = {**row.custom_answers, "answers": [item for item in row.custom_answers["answers"] if item["id"] != "allergy"]}
    row.custom_answers = answers
    row.save(update_fields=["custom_answers"])
    nothing_stored = phone.patch(url, _body({"allergy": sent, "team": "New"}), format="json")
    assert pair(stored) == pair(nothing_stored) == REFUSED
    assert stored.data == nothing_stored.data
    assert "llerg" not in str(stored.data) and "Nuts" not in str(stored.data)
    assert _values(row)["team"] == before["team"] and _edits(row) == 0


@pytest.mark.parametrize("kind", ["pat", "oauth"])
def test_a_token_changes_no_private_answer(desk, monkeypatch, kind):
    space, _event, row, staff, url = desk
    answer = staff_client(kind, staff, space, monkeypatch).patch(url, _body({"allergy": "Milk"}), format="json")
    assert answer.status_code == 403 and _values(row)["allergy"]["value"] == "Nuts"


def test_the_browser_changes_it(desk):
    _space, _event, row, staff, url = desk
    saved = client_for(staff).patch(url, _body({"allergy": "Milk"}), format="json")
    assert saved.status_code == 200, saved.data
    assert _values(row)["allergy"]["value"] == "Milk"


def test_an_answer_that_was_private_when_given_stays_private(desk):
    space, event, row, staff, url = desk
    EventFormRevision.objects.get_or_create(event=event, form_key="registration", revision=FORM["revision"], defaults={
        "schema": event.custom_form, "created_by": staff})
    reform(event, lambda question: {**question, "sensitive": False})
    assert pair(phone_client(staff, space).patch(url, _body({"allergy": "Milk"}), format="json")) == REFUSED
    assert _values(row)["allergy"]["value"] == "Nuts"


def test_an_answer_that_decides_over_a_private_one_changes_in_the_browser_only(desk):
    """`track` shows `board`, and `board` shows the private question: another track would drop the private answer."""
    space, event, row, staff, url = desk
    shown = {"field_id": "board", "op": "is_set", "value": True}
    reform(event, lambda question: {**question, "show_if": shown} if question["id"] == "allergy" else question)
    phone = phone_client(staff, space)
    for change in ({"track": {"option_id": "sw"}}, {"board": None}):
        assert pair(phone.patch(url, _body(change), format="json")) == REFUSED, change
    assert _values(row)["allergy"]["value"] == "Nuts" and _edits(row) == 0
    same = phone.patch(url, _body({"team": "River otters", "board": "ESP32", "track": {"option_id": "hw"}}), format="json")
    assert same.status_code == 200, same.data  # the phone may send the whole form back
    assert _values(row)["team"]["value"] == "River otters" and _values(row)["allergy"]["value"] == "Nuts"
    dropped = client_for(staff).patch(url, _body({"track": {"option_id": "sw"}, "board": None}), format="json")
    assert dropped.status_code == 200, dropped.data
    assert "allergy" not in _values(row)


def test_a_deciding_answer_staff_do_not_read_is_not_changed_outside_the_browser(desk):
    """`board` shows the private question and is itself named to staff as stored only: clearing it would drop both."""
    space, event, row, staff, url = desk
    shown = {"field_id": "board", "op": "is_set", "value": True}
    changes = {"allergy": {"show_if": shown},
               "board": {"required": False, "disclosure": {"organizer": False, "reviewer": False, "judge": False}}}
    reform(event, lambda question: {**question, **changes.get(question["id"], {})})
    phone = phone_client(staff, space)
    assert pair(phone.patch(url, _body({"board": None}), format="json")) == REFUSED
    assert _values(row)["allergy"]["value"] == "Nuts" and "board" in _values(row)
    assert phone.patch(url, _body({"team": "River otters"}), format="json").status_code == 200


def test_a_question_that_was_private_keeps_asking_in_a_version_one_form(desk):
    space, event, row, staff, url = desk
    EventFormRevision.objects.get_or_create(event=event, form_key="registration", revision=FORM["revision"], defaults={
        "schema": event.custom_form, "created_by": staff})
    Event.objects.filter(pk=event.pk).update(custom_form=[
        {"id": key, "label": key, "type": "short_text", "options": [], "required": False} for key in ("team", "allergy")])
    phone = phone_client(staff, space)
    assert pair(phone.patch(url, {"custom_answers": {"team": "New", "allergy": "Milk"}}, format="json")) == REFUSED
    assert phone.patch(url, {"custom_answers": {"team": "New"}}, format="json").status_code == 200
    assert _values(row)["allergy"]["value"] == "Nuts" and _values(row)["team"]["value"] == "New"


@pytest.mark.parametrize("sent", ["Milk", None])
def test_a_private_answer_of_a_replaced_form_keeps_asking(desk, sent):
    """Another form took its place and uses the question's id again, now as an open question."""
    space, event, row, staff, url = desk
    EventFormRevision.objects.create(event=event, form_key="registration", revision=1, created_by=staff,
                                     schema={**event.custom_form, "form_id": "older", "revision": 1})
    row.custom_answers = {**row.custom_answers, "form_id": "older", "form_revision": 1}
    row.save(update_fields=["custom_answers"])
    reform(event, lambda question: {**question, "sensitive": False})
    phone = phone_client(staff, space)
    assert pair(phone.patch(url, _body({"allergy": sent}), format="json")) == REFUSED
    assert _values(row)["allergy"]["value"] == "Nuts"
    assert phone.patch(url, _body({"team": "New"}), format="json").status_code == 200
    assert _values(row)["allergy"]["value"] == "Nuts" and _values(row)["allergy"]["sensitive"] is True
