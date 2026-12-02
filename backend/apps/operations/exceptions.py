"""Typed state conflicts for operations workflows."""
from rest_framework.exceptions import APIException


class OperationsInvalidTransition(APIException):
    """A valid command cannot run from the object's current state."""

    status_code = 409
    default_code = "invalid_transition"
