"""Decision 2479: a staff edit never deletes a stored answer it did not show, and never opens one to more people."""
import pytest
from django.urls import reverse

from apps.events.answer_disclosure import listed_answers, sensitive_answers
from apps.events.models import Event, EventRegistration
from apps.events.programme.form_models import EventFormRevision
from apps.forms_schema.validation import validate_form_schema
from tests.answer_contracts.event_forms import FORM
from tests.api_r2.session_clients import phone_client
from tests.events.checkin_helpers import client_for, make_staff
from tests.events.test_registration_answer_edit_v2 import _body, _values, encryption_on, world  # noqa: F401

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_events]
PRIVATE = {"sensitive": True, "disclosure": {"organizer": False, "reviewer": False, "judge": False}}
NUTS, MILK = {"id": "nuts", "label": "Nuts"}, {"id": "milk", "label": "Milk"}
KIND = {"id": "kind", "type": "short_text", "label": "Kind", "required": False}
CHOICES = {"type": "single_choice", "options": [NUTS, MILK]}


@pytest.fixture
def desk(world):  # noqa: F811
    space, event, member, row = world
    return space, event, member, row, make_staff(space, "keeps-answers"), reverse("admin-event-registration-answers", args=[row.pk])


def publish(event, staff, questions, revision=FORM["revision"]):
    """The form as its editor saves it, with the history the disclosure rule reads. The revision the clients send is
    kept, so the earlier forms take the lower numbers."""
    form = validate_form_schema({**FORM, "revision": revision, "questions": questions})
    EventFormRevision.objects.create(event=event, form_key="registration", revision=revision, schema=form, created_by=staff)
    Event.objects.filter(pk=event.pk).update(custom_form=form)
    return Event.objects.get(pk=event.pk)


def note_question(**changes):
    return {"id": "note", "type": "short_text", "label": "Note", "required": True, **changes}


def answered(row, note, stored):
    """This person answered `note` in the earlier form."""
    row.custom_answers = {"version": 2, "form_id": FORM["form_id"], "form_revision": 1, "answers": [
        {"id": "team", "label": "Team name", "type": "short_text", "value": "Otters"},
        {"id": "note", "label": "Note", "type": note["type"], **stored, **({"sensitive": True} if note.get("sensitive") else {})}]}
    row.save(update_fields=["custom_answers"])


def reading(event, row):
    """(what a staff list shows, what finance reads) of the one answer."""
    row = EventRegistration.objects.get(pk=row.pk)
    return ([item for item in listed_answers(event, row.custom_answers)["answers"] if item["id"] == "note"],
            [item for item in sensitive_answers(event, row.custom_answers) if item["id"] == "note"])


CHANGES = {
    "question removed": (note_question(), {"value": "Nuts"}, None),
    "option removed": (note_question(**CHOICES), {"value": {"option_id": "nuts"}, "display_labels": ["Nuts"]},
                       note_question(type="single_choice", options=[MILK])),
    "one of several options removed": (
        note_question(type="multi_choice", options=[NUTS, MILK]),
        {"value": {"option_ids": ["nuts", "milk"]}, "display_labels": ["Nuts", "Milk"]},
        note_question(type="multi_choice", options=[MILK])),
    "type changed": (note_question(), {"value": "Nuts"}, note_question(type="number")),
    "type changed to an age": (note_question(), {"value": "Nuts"}, note_question(type="age_at_event", required=False)),
    "hidden by a new condition": (note_question(), {"value": "Nuts"}, note_question(
        show_if={"field_id": "kind", "op": "is_set", "value": True})),
}


@pytest.mark.parametrize("session", ["browser", "phone"])
@pytest.mark.parametrize("private", [True, False], ids=["private", "ordinary"])
@pytest.mark.parametrize("change", CHANGES)
def test_an_ordinary_correction_keeps_what_the_form_no_longer_asks(desk, change, private, session):
    space, event, _member, row, staff, url = desk
    before, stored, after = CHANGES[change]
    marks = PRIVATE if private else {}
    publish(event, staff, [FORM["questions"][0], KIND, {**before, **marks}], revision=1)
    answered(row, before | marks, stored)
    ages = after and after["type"] == "age_at_event"
    event = publish(event, staff, [FORM["questions"][0], KIND, *([{**after, **({} if ages else marks)}] if after else [])])
    kept, seen = _values(row)["note"], reading(event, row)
    client = client_for(staff) if session == "browser" else phone_client(staff, space)
    for name in ("River otters", "Otters again"):  # a second edit keeps it as well
        saved = client.patch(url, _body({"team": name}), format="json")
        assert saved.status_code == 200, saved.data
        now = _values(row)
        assert now["team"]["value"] == name
        assert {key: value for key, value in now["note"].items() if key != "shared"} == kept
        assert reading(event, row) == seen
        assert not private or "uts" not in str(saved.data)
    assert bool(seen[1]) is private and bool(seen[0][0].get("withheld")) is private


def test_sending_back_what_the_form_showed_changes_nothing_and_a_new_answer_replaces_it(desk):
    _space, event, _member, row, staff, url = desk
    publish(event, staff, [FORM["questions"][0], note_question(**CHOICES)], revision=1)
    answered(row, note_question(**CHOICES), {"value": {"option_id": "nuts"}, "display_labels": ["Nuts"]})
    publish(event, staff, [FORM["questions"][0], note_question(type="single_choice", options=[MILK])])
    client = client_for(staff)
    shown = client.get(url).data["answers"]
    assert client.patch(url, _body({**shown, "team": "New"}), format="json").status_code == 200
    assert _values(row)["note"]["value"] == {"option_id": "nuts"}
    assert client.patch(url, _body({"note": {"option_id": "gone"}}), format="json").status_code == 400
    assert client.patch(url, _body({"note": {"option_id": "milk"}}), format="json").status_code == 200
    assert _values(row)["note"]["value"] == {"option_id": "milk"}


def test_an_answer_given_in_private_stays_private_when_its_question_opens_and_leaves(desk):
    """The edit moves the answers to the revision of today, so the kept one says itself who reads it."""
    _space, event, _member, row, staff, url = desk
    closed = {"disclosure": {"organizer": False, "reviewer": False, "judge": False}}
    publish(event, staff, [FORM["questions"][0], note_question(**closed)], revision=1)
    answered(row, note_question(), {"value": "Nuts"})
    event = publish(event, staff, [FORM["questions"][0], note_question(required=False)])
    client = client_for(staff)
    assert client.patch(url, _body({"team": "New"}), format="json").status_code == 200
    assert reading(event, row)[0][0]["withheld"] is True
    Event.objects.filter(pk=event.pk).update(custom_form={**event.custom_form, "questions": event.custom_form["questions"][:1]})
    assert client.patch(url, _body({"team": "Newer"}), format="json").status_code == 200
    assert reading(Event.objects.get(pk=event.pk), row)[0][0]["withheld"] is True
    assert _values(row)["note"]["value"] == "Nuts"


def test_a_question_staff_hide_by_their_own_change_still_loses_its_answer(desk):
    _space, _event, _member, row, staff, url = desk
    assert client_for(staff).patch(url, _body({"track": {"option_id": "sw"}}), format="json").status_code == 200
    assert "board" not in _values(row)


def test_the_member_still_removes_it(desk):
    space, event, member, row, staff, _url = desk
    publish(event, staff, [FORM["questions"][0], note_question()], revision=1)
    answered(row, note_question(), {"value": "Nuts"})
    publish(event, staff, [FORM["questions"][0]])
    url = reverse("member-event-registration-answers", args=[space.pk, row.pk])
    assert client_for(member).patch(url, _body({"team": "New"}), format="json").status_code == 200
    assert "note" not in _values(row)


@pytest.mark.parametrize("form", [None, [
    {"id": "team", "label": "Team name", "type": "short_text", "options": [], "required": True}]])
def test_a_form_without_versions_keeps_the_older_answers_and_their_privacy(desk, form):
    space, event, _member, row, staff, url = desk
    publish(event, staff, [FORM["questions"][0], note_question(**PRIVATE)], revision=1)
    answered(row, note_question(**PRIVATE), {"value": "Nuts"})
    Event.objects.filter(pk=event.pk).update(custom_form=form)
    event = Event.objects.get(pk=event.pk)
    saved = phone_client(staff, space).patch(url, {"custom_answers": {"team": "New"} if form else {}}, format="json")
    assert saved.status_code == 200, saved.data
    assert "Nuts" not in str(saved.data) and _values(row)["note"]["value"] == "Nuts"
    assert reading(event, row)[0][0]["withheld"] is True and reading(event, row)[1]
    assert _values(row)["team"]["value"] == ("New" if form else "Otters")


def test_a_version_one_form_keeps_what_it_no_longer_asks(desk):
    _space, event, _member, row, staff, url = desk
    row.custom_answers = {"version": 1, "answers": [
        {"id": "team", "label": "Team name", "type": "short_text", "value": "Otters"},
        {"id": "size", "label": "Size", "type": "single_choice", "value": "L"},
        {"id": "old", "label": "Old", "type": "short_text", "value": "Kept"}]}
    row.save(update_fields=["custom_answers"])
    Event.objects.filter(pk=event.pk).update(custom_form=[
        {"id": "team", "label": "Team name", "type": "short_text", "options": [], "required": True},
        {"id": "size", "label": "Size", "type": "single_choice", "options": ["M"], "required": True}])
    client = client_for(staff)
    shown = client.get(url).data["answers"]
    for sent in ({**shown, "team": "New"}, {"team": "New"}):
        assert client.patch(url, {"custom_answers": sent}, format="json").status_code == 200
        assert {key: value["value"] for key, value in _values(row).items()} == {"team": "New", "size": "L", "old": "Kept"}
    assert client.patch(url, {"custom_answers": {"team": "New", "size": "M"}}, format="json").status_code == 200
    assert _values(row)["size"]["value"] == "M" and _values(row)["old"]["value"] == "Kept"


CLOSED = {"disclosure": {"organizer": False, "reviewer": False, "judge": False}}


@pytest.mark.parametrize("staff_first", [True, False], ids=["marked by a staff edit", "never marked"])
@pytest.mark.parametrize("marks", [CLOSED, PRIVATE], ids=["closed", "private"])
def test_the_members_edit_of_one_answer_opens_no_other(desk, marks, staff_first):
    """The question is open today; the answer was given while it was closed."""
    space, event, member, row, staff, url = desk
    publish(event, staff, [FORM["questions"][0], note_question(**marks)], revision=1)
    answered(row, note_question(**marks), {"value": "Nuts"})
    event = publish(event, staff, [FORM["questions"][0], note_question(printable=True)])
    if staff_first:
        assert client_for(staff).patch(url, _body({"team": "New"}), format="json").status_code == 200
    own = reverse("member-event-registration-answers", args=[space.pk, row.pk])
    for name in ("Newer", "Newest"):
        assert client_for(member).patch(own, _body({"team": name}), format="json").status_code == 200
        assert _values(row)["note"]["value"] == "Nuts" and reading(event, row)[0][0]["withheld"] is True
    assert bool(reading(event, row)[1]) is (marks is PRIVATE)
    assert client_for(member).patch(own, _body({"note": "Milk"}), format="json").status_code == 200
    assert reading(event, row)[0][0]["value"] == "Milk"  # given again, under the promise of today's form


@pytest.mark.parametrize("staff_first", [True, False], ids=["marked by a staff edit", "never marked"])
def test_a_badge_prints_only_what_the_staff_list_shows(desk, staff_first):
    from apps.events.badge_snapshot import answer_values
    from apps.events.services_badges import prepare_badges
    from tests.gap_crew_local.test_crew_chip_pages_funnel import admitted_badge_read
    _space, event, _member, row, staff, url = desk
    publish(event, staff, [FORM["questions"][0], note_question(**CLOSED)], revision=1)
    answered(row, note_question(), {"value": "Nuts"})
    event = publish(event, staff, [FORM["questions"][0], note_question(printable=True)])
    if staff_first:
        assert client_for(staff).patch(url, _body({"team": "Otters"}), format="json").status_code == 200
    row = EventRegistration.objects.get(pk=row.pk)
    assert answer_values(event, row, {"field:team", "field:note"}) == {"field:team": "Otters"}
    with admitted_badge_read(event, staff):
        _template, (sheet,) = prepare_badges(
            event, [row.pk], actor=staff, template_override={"fields": ["custom:team", "custom:note"]})
    assert sheet.authorized_fields == (("Team name", "Otters"), ("Note", ""))
