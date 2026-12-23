"""Whether anything stored still needs one version of a space's data key.

Disabling a version that a stored value names makes that value unreadable, so every caller
that retires a key asks here first. The answer is the name of the first place that still uses
it (never a value), which is also the reason given for keeping the key.
"""
from django.apps import apps
from django.db.models import TextField
from django.db.models.functions import Cast

from .registry import fields_for_label, registered_labels

# Append-only JSON history that embeds envelopes. It is never re-encrypted, so the version that
# wrote it is still needed after the row's own column has moved on: (model, field, makerspace path).
HISTORY_FIELDS = (("events.EventAnswerDerivation", "source_history", "event__makerspace_id"),)


def reference_to(makerspace_id, version):
    """``"app.Model.field"`` still holding data under ``version``, or None when nothing does."""
    prefix = f"pii:gcm:v1:{version}:"
    for label in registered_labels():
        fields = fields_for_label(label)
        try:
            model = apps.get_model(label)
        except LookupError:
            return label  # its rows cannot be checked from here: in doubt, the key stays
        path = fields[0].makerspace_path.replace(".", "__")
        rows = model._base_manager.filter(**{path: makerspace_id})
        for field in fields:
            if rows.filter(**{f"{field.field_name}__startswith": prefix}).exists():
                return f"{label}.{field.field_name}"
    for label, name, path in HISTORY_FIELDS:
        rows = apps.get_model(label)._base_manager.filter(**{path: makerspace_id})
        if rows.annotate(_history=Cast(name, TextField())).filter(_history__contains=prefix).exists():
            return f"{label}.{name}"
    return None
