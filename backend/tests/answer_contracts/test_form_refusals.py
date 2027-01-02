"""What a screen gets when the questions changed after it loaded the form (api-contract-r2 F5), without a database."""
from unittest.mock import create_autospec
from types import SimpleNamespace

import pytest

from apps.events import services_capabilities, services_preflight, services_registration_receipts
from apps.events.services_registration_preparation import ordinary_form
from apps.forms_schema.submission import FormContextConflict, validate_submission
from apps.hardware_requests.exceptions import workflow_exception_handler

from . import event_forms
from .schema import as_json, fixture

FORM = event_forms.stored_forms()["form"]


@ordinary_form
def edit_registration_answers(registration, actor=None, custom_answers=None, form_payload=None):
    raise AssertionError("an old request must not reach the registration")


def refusal(error):
    response = workflow_exception_handler(error, {"view": None, "request": None})
    return as_json({"status": response.status_code, "body": response.data})


def old_revision():
    descriptor = {"schema_version": 2, "form_id": FORM["form_id"], "revision": FORM["revision"] - 1}
    with pytest.raises(FormContextConflict) as refused:
        validate_submission(schema=FORM, payload={"form": descriptor, "answers": {"team": "Otters"}})
    return refusal(refused.value)


def version_one_request(monkeypatch):
    monkeypatch.setattr(services_preflight, "preflight", lambda *args, **kwargs: None)
    monkeypatch.setattr(services_capabilities, "admit_capabilities", create_autospec(services_capabilities.admit_capabilities, return_value=None))
    monkeypatch.setattr(services_registration_receipts, "find_receipt", lambda *args: None)
    registration = SimpleNamespace(pk=31, member=SimpleNamespace(pk=5), event=event_forms.event(FORM))
    with pytest.raises(Exception) as refused:
        edit_registration_answers(registration, custom_answers={"team": "Otters"})
    return refusal(refused.value)


def test_the_refusals_a_screen_recovers_from_are_the_real_ones(monkeypatch):
    assert fixture("form-refusals.json") == {
        "old_revision": old_revision(), "version_one_request": version_one_request(monkeypatch)}
