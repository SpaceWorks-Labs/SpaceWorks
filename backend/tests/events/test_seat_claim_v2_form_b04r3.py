"""B04-r3 F4: a bought seat on a version 2 form is claimed with answers prepared before the transaction."""
import base64
from uuid import uuid4

import pytest

from apps.events.models import EventRegistration
from apps.events.credentials.models import EventRegistrationCredential
from tests.events.collab_helpers import client_for
from tests.events.test_seat_claim_requirements_b04 import _bought

pytestmark = pytest.mark.django_db

@pytest.fixture(autouse=True)
def credential_keys(settings):
    settings.EVENT_REGISTRATION_CREDENTIAL_KEY_VERSION = 1
    settings.EVENT_REGISTRATION_CREDENTIAL_KEYS = {"1": base64.b64encode(b"e" * 32).decode()}
    settings.EVENT_REGISTRATION_CREDENTIAL_DIGEST_KEY = base64.b64encode(b"d" * 32).decode()


FORM = {"schema_version": 2, "form_id": "seat", "revision": 1, "questions": []}


def _payload(operation=True):
    body = {"form": {"schema_version": 2, "form_id": "seat", "revision": 1}, "answers": {}}
    if operation:
        body["operation_id"] = str(uuid4())
    return {"form_payload": body}


@pytest.mark.parametrize("earlier_cancelled", [False, True])
def test_a_version_2_seat_claim_stores_answers_and_issues_the_credential(django_capture_on_commit_callbacks,
                                                                         earlier_cancelled):
    event, buyer, friend, own, link = _bought(django_capture_on_commit_callbacks)
    type(event).objects.filter(pk=event.pk).update(custom_form=FORM)
    for person, url in ((friend, link), (buyer, own)):
        if earlier_cancelled:
            EventRegistration.objects.create(event=event, member=person, name="Earlier", email=person.email,
                                             status="cancelled", registration_audience="accounts")
        client = client_for(person)
        refused = client.post(url, _payload(operation=False), format="json")
        assert refused.status_code == 400 and "operation_required" in str(refused.data), refused.data
        with django_capture_on_commit_callbacks(execute=True):
            taken = client.post(url, _payload(), format="json")
        assert taken.status_code == 201, taken.data
        row = EventRegistration.objects.filter(event=event, member=person).exclude(status="cancelled").get()
        assert row.custom_answers["version"] == 2
        assert EventRegistrationCredential.objects.filter(registration=row).exists()
