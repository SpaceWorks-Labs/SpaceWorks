"""Validate platform-owned billing wording before it can enter the mail worker."""
from string import Formatter
from django.utils.translation import gettext
from rest_framework.exceptions import ValidationError

KINDS = {"issued", "paid", "voided", "due_soon", "overdue"}
FIELDS = {"number", "kind", "amount", "currency", "due_on"}


def validate(value):
    if isinstance(value, dict) and set(value).issubset({"tenant", "operator"}) and value:
        return {audience: _kinds(fields) for audience, fields in value.items()}
    return _kinds(value)


def _kinds(value):
    if not isinstance(value, dict) or set(value) - KINDS:
        raise ValidationError(gettext("Choose a supported billing notice."))
    for fields in value.values():
        if not isinstance(fields, dict) or set(fields) - {"subject", "body"}:
            raise ValidationError(gettext("Only subject and body may be customised."))
        for key, text in fields.items():
            if not isinstance(text, str) or not text.strip() or len(text) > (200 if key == "subject" else 10000):
                raise ValidationError(gettext("Enter bounded, non-empty billing wording."))
            if key == "subject" and any(ord(character) < 32 or ord(character) == 127 for character in text):
                raise ValidationError(gettext("Invoice subjects must fit on one line without control characters."))
            try:
                for _, name, spec, conversion in Formatter().parse(text):
                    if name is not None and (name not in FIELDS or spec or conversion):
                        raise ValueError()
            except ValueError:
                raise ValidationError(gettext("Use only the supported invoice placeholders.")) from None
    return value
