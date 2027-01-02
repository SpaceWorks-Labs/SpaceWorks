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
    offered = {**schema, "questions": [q for q in schema["questions"] if collects(q.get("type"))]}
    if "sections" in schema:
        offered["sections"] = _moved_sections(schema, {q["id"] for q in offered["questions"]})
    return offered


def _moved_sections(schema, kept):
    """A heading must sit above a real question: one above a left-out question moves to the next, else goes."""
    order, sections = [q["id"] for q in schema["questions"]], []
    for section in schema["sections"]:
        below = order[order.index(section["before"]):]
        before = next((qid for qid in below if qid in kept), None)
        if before is not None:
            sections.append({**section, "before": before})
    return sections


def saved_form(raw, *, stored=None, context=None):
    """The one way a form is written. A new or changed form with an age question is refused while ages cannot
    be collected; a form saved earlier and sent back unchanged passes, so its owner stays editable."""
    schema = validate_form_schema(raw, context=context)
    if not settings.PII_ENCRYPTION_ENABLED and asks_age(schema) and schema != stored:
        raise ValidationError(gettext("Age questions need protected-data encryption, which is off on this server. "
                                      "Remove the age question, or ask the server operator to turn encryption on."),
                              code="event_pii_unavailable")
    return schema
