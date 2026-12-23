"""backend-B01 F2: which batch errors belong to one certificate, and their codes (no database)."""
import pytest
from django.db import OperationalError
from rest_framework.exceptions import NotFound, ValidationError

from apps.events.certificates import item_failures
from apps.events.credentials.errors import CredentialKeyUnavailable


@pytest.mark.parametrize(("error", "code"), [
    (ValidationError({"layout": "x"}), "layout_does_not_fit"),
    (ValidationError({"layers": "x"}), "certificate_invalid"),
    (NotFound(), "certificate_ineligible"),
])
def test_a_deterministic_refusal_is_recorded_on_its_item(error, code):
    assert isinstance(error, item_failures.PERMANENT)
    assert item_failures.code_for(error) == code
    assert item_failures.reason_for(code)


@pytest.mark.parametrize("error", [OperationalError("x"), CredentialKeyUnavailable()])
def test_an_outage_is_left_to_the_retry(error):
    assert not isinstance(error, item_failures.PERMANENT)
