"""A control form for a closed space answers with a form error, not with a server error."""
from rest_framework.exceptions import NotFound, ValidationError

from apps.makerspaces.admin_limits import form_limit_error


def test_a_closed_space_becomes_a_form_error():
    error = form_limit_error(NotFound())
    assert (error.message, error.code) == ("Not found.", "not_found")


def test_a_reached_limit_keeps_its_own_code():
    error = form_limit_error(ValidationError({"detail": "Limit reached.", "code": "limit_reached"}))
    assert (error.message, error.code) == ("Limit reached.", "limit_reached")
