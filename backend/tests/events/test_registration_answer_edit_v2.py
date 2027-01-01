"""A version 2 registration is corrected by its member and by staff (api-contract-r2 F3)."""
from base64 import b64encode
from uuid import uuid4

import pytest
from django.urls import reverse

from apps.audit.models import AuditLog
from apps.encryption.services import get_or_create_active_dek
from apps.events.answer_derivations.models import EventAnswerDerivation
from apps.events.models import EventRegistration
from tests.answer_contracts.event_forms import AGE, FORM
from tests.encryption.conftest import enabled_encryption
from tests.events.checkin_helpers import client_for, make_event, make_member, make_space, make_staff

pytestmark = [pytest.mark.django_db, pytest.mark.area_events, pytest.mark.area_audit]
DESCRIPTOR = {"schema_version": 2, "form_id": FORM["form_id"], "revision": FORM["revision"]}


@pytest.fixture(autouse=True)
def encryption_on():
    """A birth date is accepted only while protected data is encrypted."""
    with enabled_encryption():
        yield


@pytest.fixture
def world(settings):
    from apps.forms_schema.validation import validate_form_schema
    # Registering issues an entry code; the test runner has no credential keys of its own.
    settings.EVENT_REGISTRATION_CREDENTIAL_KEY_VERSION = 1
    settings.EVENT_REGISTRATION_CREDENTIAL_KEYS = {"1": b64encode(b"a" * 32).decode()}
    settings.EVENT_REGISTRATION_CREDENTIAL_DIGEST_KEY = b64encode(b"d" * 32).decode()
    space = make_space("answers-v2")
    event = make_event(space, custom_form=validate_form_schema({**FORM, "questions": [*FORM["questions"], AGE]}))
    get_or_create_active_dek(space.pk)  # staff publishing an event provisions the space's key; this row skips that
    member = make_member(space, "answers-v2-member")
    client = client_for(member)
    from apps.events.hackathons.api_context import event_context
    context = event_context(event)
    created = client.post(reverse("public-event-register", args=[space.slug, event.public_token]), {
        "form": DESCRIPTOR, "operation_id": str(uuid4()),
        "answers": {"team": "Otters", "track": {"option_id": "hw"}, "board": "ESP32", "school": "Maker College", "allergy": "Nuts"},
        "derivations": {"age": {"source": {"kind": "inline_dob", "date_of_birth": "2004-05-12"},
                                "reviewed_event_date_revision": context["event_date_revision"],
                                "reviewed_as_of_date": context["as_of_date"]}},
        "save_choices": {"date_of_birth": False, "institution": False}, "saved_detail_versions": {}}, format="json")
    assert created.status_code == 201, created.data
    return space, event, member, EventRegistration.objects.get(event=event, member=member)


def _edits(row):
    return AuditLog.objects.filter(action="event.registration_answers_edited", target_id=str(row.pk)).count()


def _body(answers, **extra):
    return {"form": DESCRIPTOR, "operation_id": str(uuid4()), "answers": answers, **extra}


def _values(row):
    return {item["id"]: item for item in EventRegistration.objects.get(pk=row.pk).custom_answers["answers"]}


def test_staff_correct_one_answer_and_the_age_and_private_answer_stay(world):
    space, _event, _member, row = world
    before = _values(row)
    source = EventAnswerDerivation.objects.values().get(registration=row)
    client = client_for(make_staff(space, "answers-v2-staff"))
    url = reverse("admin-event-registration-answers", args=[row.pk])
    read = client.get(url)
    assert read.status_code == 200 and "Nuts" not in str(read.data), read.data
    assert read.data["stored"] == ["age", "allergy"]
    body = _body({"team": "River otters", "school": None})
    saved = client.patch(url, body, format="json")
    assert saved.status_code == 200, saved.data
    after = _values(row)
    assert after.pop("team")["value"] == "River otters"
    assert after == {key: value for key, value in before.items() if key not in ("team", "school")}
    assert EventAnswerDerivation.objects.values().get(registration=row) == source
    assert _edits(row) == 1
    assert client.patch(url, body, format="json").status_code == 200 and _edits(row) == 1


def test_the_member_corrects_their_own_answers_and_nobody_elses(world):
    space, event, member, row = world
    url = reverse("member-event-registration-answers", args=[space.pk, row.pk])
    client = client_for(member)
    assert client.get(url).data["answers"]["allergy"] == "Nuts"
    saved = client.patch(url, _body({"allergy": "Milk"}), format="json")
    assert saved.status_code == 200, saved.data
    assert saved.data["answers"]["allergy"] == "Milk" and _edits(row) == 1
    other = client_for(make_member(space, "answers-v2-other"))
    assert other.get(url).status_code == 404
    assert other.patch(url, _body({"allergy": "None"}), format="json").status_code == 404
    EventRegistration.objects.filter(pk=row.pk).update(status="cancelled")
    closed = client.patch(url, _body({"allergy": "None"}), format="json")
    assert (closed.status_code, closed.data["code"]) == (409, "answers_closed")
    assert _edits(row) == 1


def test_an_old_form_is_refused_in_words_and_changes_nothing(world):
    space, _event, _member, row = world
    client = client_for(make_staff(space, "answers-v2-old"))
    url = reverse("admin-event-registration-answers", args=[row.pk])
    before = _values(row)
    stale = client.patch(url, {**_body({"team": "New"}), "form": {**DESCRIPTOR, "revision": 1}}, format="json")
    assert (stale.status_code, stale.data["code"]) == (409, "form_revision_changed")
    legacy = client.patch(url, {"custom_answers": {"team": "New"}}, format="json")
    assert legacy.status_code == 400 and "operation_required" in str(legacy.data) and "Load the page again" in str(legacy.data)
    assert _values(row) == before and _edits(row) == 0


def test_registering_again_keeps_the_first_answers_and_says_so(world):
    """api-contract-r2 F6: the reply of the first request was lost and the member corrected an answer."""
    space, event, member, row = world
    url, client = reverse("public-event-register", args=[space.slug, event.public_token]), client_for(member)
    from apps.events.hackathons.api_context import event_context
    context = event_context(event)
    body = _body({"team": "Changed", "track": {"option_id": "sw"}}, derivations={"age": {
        "source": {"kind": "inline_dob", "date_of_birth": "2004-05-12"},
        "reviewed_event_date_revision": context["event_date_revision"], "reviewed_as_of_date": context["as_of_date"]}})
    again = client.post(url, body, format="json")
    assert again.status_code == 201, again.data
    assert again.data["already_registered"] is True and again.data["registration_id"] == row.pk
    assert _values(row)["team"]["value"] == "Otters"
    assert client.post(url, body, format="json").data["already_registered"] is True


def test_after_an_approval_only_staff_correct_and_an_old_version_is_not_approved(world):
    """api-contract-r3 F1."""
    from apps.events.models import Event
    space, event, member, row = world
    Event.objects.filter(pk=event.pk).update(registration_requires_approval=True)
    EventRegistration.objects.filter(pk=row.pk).update(status="pending_approval")
    row.refresh_from_db()
    mine, staff = client_for(member), client_for(make_staff(space, "answers-v2-approve"))
    url = reverse("member-event-registration-answers", args=[space.pk, row.pk])
    approve = reverse("admin-event-registration-approve", args=[row.pk])
    bulk = reverse("admin-bulk-event-registrations", args=["approve"])
    assert mine.patch(url, _body({"team": "River otters"}), format="json").status_code == 200
    stale = staff.post(approve, {"expected_version": row.version}, format="json")
    assert (stale.status_code, stale.data["code"]) == (409, "stale_version")
    batch = staff.post(bulk, {"ids": [row.pk], "versions": {str(row.pk): row.version}}, format="json")
    assert (batch.status_code, batch.data["cause"]["code"]) == (409, "stale_version")
    row.refresh_from_db()
    assert row.status == "pending_approval"
    assert staff.post(approve, {"expected_version": row.version}, format="json").status_code == 200
    closed = mine.patch(url, _body({"team": "Changed later"}), format="json")
    assert (closed.status_code, closed.data["code"]) == (409, "answers_closed")
    assert mine.get(url).data["closed_by_approval"] is True
    corrected = staff.patch(reverse("admin-event-registration-answers", args=[row.pk]), _body({"team": "By staff"}), format="json")
    assert corrected.status_code == 200, corrected.data


def test_staff_learn_nothing_from_a_guessed_birth_date(world):
    """api-contract-r3 F2: the right and the wrong date get one answer, and both tries are audited."""
    from apps.events.models import Event
    from apps.forms_schema.validation import validate_form_schema
    space, event, _member, row = world
    born = {"id": "born", "type": "date_of_birth", "label": "Date of birth", "required": False}
    Event.objects.filter(pk=event.pk).update(
        custom_form=validate_form_schema({**FORM, "questions": [*FORM["questions"], AGE, born]}))
    staff = client_for(make_staff(space, "answers-v2-guess"))
    url = reverse("admin-event-registration-answers", args=[row.pk])
    before = _values(row)
    replies = [staff.patch(url, _body({"born": guess}), format="json") for guess in ("2004-05-12", "1999-01-01")]
    assert [reply.status_code for reply in replies] == [400, 400]
    assert replies[0].data == replies[1].data and "owner_consent_required" in str(replies[0].data)
    assert _values(row) == before and _edits(row) == 0
    assert AuditLog.objects.filter(action="event.registration.birth_date_refused", target_id=str(row.pk)).count() == 2
