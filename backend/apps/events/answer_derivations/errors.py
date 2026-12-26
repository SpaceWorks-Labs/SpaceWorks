"""Safe programme errors; never interpolate a birth date or envelope."""

from django.utils.translation import gettext
from rest_framework.exceptions import APIException


class DerivationError(APIException):
    def __init__(self, code, detail, *, status=400, fields=None, **extra):
        self.status_code = status
        super().__init__({"code": code, "detail": detail, "fields": fields or {}})
        # DRF's default error conversion stringifies integers. Revision metadata
        # is a typed contract field and must remain a JSON number.
        self.detail.update(extra)


def pii_unavailable():
    return DerivationError(
        "event_pii_unavailable", gettext("Event pii unavailable."), status=503,
        readiness_action="Configure host protected-data encryption before collecting birth dates.",
    )


def age_question_refusal(schema):
    """The message for a form that asks for an age this server cannot collect, else None."""
    from django.conf import settings
    questions = (schema or {}).get("questions", [])
    if settings.PII_ENCRYPTION_ENABLED or not any(q.get("type") == "age_at_event" for q in questions):
        return None
    return gettext("Age questions need protected-data encryption, which is off on this server. "
                   "Remove the age question, or ask the server operator to turn encryption on.")
