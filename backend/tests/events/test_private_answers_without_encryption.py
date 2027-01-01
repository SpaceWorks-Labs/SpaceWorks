"""PII_ENCRYPTION_ENABLED is off by default: private answers still work, age questions are refused at save."""
from base64 import b64encode
from uuid import uuid4

import pytest
from django.urls import reverse
from rest_framework.exceptions import ValidationError

from apps.events.answer_derivations.errors import stored_age_question_notice
from apps.events.models import EventRegistration
from apps.events.registration_form_adapter import validate_registration_form
from apps.events.services_core import _canonical_form
from apps.forms_schema.serializers import StoredFormField
from apps.forms_schema.submission import validate_submission
from apps.forms_schema.validation import validate_form_schema
from tests.answer_contracts.event_forms import AGE, FORM
from tests.events.checkin_helpers import client_for, make_event, make_member, make_space, make_staff

PLAIN = {**FORM, "questions": [q for q in FORM["questions"] if q["type"] != "age_at_event"]}


def test_an_age_question_is_refused_when_the_form_is_saved(settings):
    settings.PII_ENCRYPTION_ENABLED = False
    with pytest.raises(ValidationError, match="protected-data encryption"):
        _canonical_form({**PLAIN, "questions": [*PLAIN["questions"], AGE]})
    assert _canonical_form(PLAIN)["questions"]
    settings.PII_ENCRYPTION_ENABLED = True
    assert _canonical_form({**PLAIN, "questions": [*PLAIN["questions"], AGE]})


@pytest.mark.django_db
def test_a_private_answer_is_collected_and_stays_hidden_without_encryption(settings):
    settings.PII_ENCRYPTION_ENABLED = False
    # Registering issues an entry code; the test runner has no credential keys of its own.
    settings.EVENT_REGISTRATION_CREDENTIAL_KEY_VERSION = 1
    settings.EVENT_REGISTRATION_CREDENTIAL_KEYS = {"1": b64encode(b"a" * 32).decode()}
    settings.EVENT_REGISTRATION_CREDENTIAL_DIGEST_KEY = b64encode(b"d" * 32).decode()
    space = make_space("private-no-encryption")
    event = make_event(space, custom_form=validate_form_schema(PLAIN))
    client = client_for(make_member(space, "private-no-encryption-member"))
    created = client.post(reverse("public-event-register", args=[space.slug, event.public_token]), {
        "form": {"schema_version": 2, "form_id": FORM["form_id"], "revision": FORM["revision"]},
        "operation_id": str(uuid4()),
        "answers": {"team": "Otters", "track": {"option_id": "hw"}, "board": "ESP32",
                    "school": "Maker College", "allergy": "Nuts"},
        "save_choices": {"institution": False}, "saved_detail_versions": {}}, format="json")
    assert created.status_code == 201, created.data
    row = EventRegistration.objects.get(event=event)
    read = client_for(make_staff(space, "private-no-encryption-staff")).get(
        reverse("admin-event-registration-answers", args=[row.pk]))
    assert read.status_code == 200 and "Nuts" not in str(read.data), read.data


def test_a_form_saved_earlier_is_offered_and_accepted_without_its_age_question(settings):
    stored = validate_form_schema({**PLAIN, "questions": [*PLAIN["questions"], AGE]})
    answers = {"team": "Otters", "track": {"option_id": "hw"}, "board": "ESP32",
               "school": "Maker College", "allergy": "Nuts"}
    settings.PII_ENCRYPTION_ENABLED = False
    assert "age" not in [q["id"] for q in StoredFormField().to_representation(stored)["questions"]]
    accepted = validate_registration_form({"answers": answers, "save_choices": {"institution": False}}, schema=stored,
                                          subject=None, validator=validate_submission, application=True)
    assert accepted.require_subject(None).derivations == {}
    assert "without the age question" in stored_age_question_notice(stored)
    settings.PII_ENCRYPTION_ENABLED = True
    assert StoredFormField().to_representation(stored) == stored and stored_age_question_notice(stored) is None
