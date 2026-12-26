"""Questions this server can collect: an age is stored only as encrypted data (PII_ENCRYPTION_ENABLED)."""
from django.conf import settings
from django.core.exceptions import ValidationError
from django.utils.translation import gettext

from .validation import validate_form_schema


def asks_age(schema):
    return isinstance(schema, dict) and any(q.get("type") == "age_at_event" for q in schema.get("questions", []))


def collects(kind):
    return kind != "age_at_event" or settings.PII_ENCRYPTION_ENABLED


def collectable_form(schema):
    """The form as it is offered: a stored age question is left out while it cannot be collected."""
    if settings.PII_ENCRYPTION_ENABLED or not asks_age(schema):
        return schema
    return {**schema, "questions": [q for q in schema["questions"] if collects(q.get("type"))]}


def saved_form(raw, *, stored=None, context=None):
    """The one way a form is written. A new or changed form with an age question is refused while ages cannot
    be collected; a form saved earlier and sent back unchanged passes, so its owner stays editable."""
    schema = validate_form_schema(raw, context=context)
    if not settings.PII_ENCRYPTION_ENABLED and asks_age(schema) and schema != stored:
        raise ValidationError(gettext("Age questions need protected-data encryption, which is off on this server. "
                                      "Remove the age question, or ask the server operator to turn encryption on."),
                              code="event_pii_unavailable")
    return schema
