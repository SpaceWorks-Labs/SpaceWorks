"""Which versions of a space's data key are still needed: the one rule, for live rows and for backups.

A version is needed by whatever names it in an envelope: a mapped column, or the append-only
history of ``HISTORY_FIELDS``. ``reference_to`` asks the live tables; every caller that retires a
key asks it first, because a value under a disabled key cannot be read. The answer is the name of
the first place that still uses the version (never a value), the reason given for keeping it.

``versions_named_in`` asks the same of rows taken from a backup. A kept one-space backup does not
stop a version from being disabled: key rows are never deleted and disabled ones are re-wrapped
too, so the version stays there for restoring until the last backup that needs it is gone.
A restore puts it back in use with ``key_reopen.reopen_versions`` (decision 2245).
"""
import json
import re

from django.apps import apps
from django.db.models import TextField
from django.db.models.functions import Cast

from .registry import fields_for_label, registered_labels

# Append-only JSON history that embeds envelopes. It is never re-encrypted, so the version that
# wrote it is still needed after the row's own column has moved on: (model, field, makerspace path).
HISTORY_FIELDS = (("events.EventAnswerDerivation", "source_history", "event__makerspace_id"),)
_ENVELOPE = re.compile(r"pii:gcm:v1:([0-9]+):")


def backup_labels():
    """Every record type whose archived rows can name a key version."""
    return tuple(dict.fromkeys((*registered_labels(), *(label for label, _name, _path in HISTORY_FIELDS))))


def versions_named_in(label, rows):
    """Key versions named by raw archived rows (``{"pk": ..., "fields": {...}}``) of one model."""
    mapped = [field.field_name for field in fields_for_label(label)]
    history = [name for model, name, _path in HISTORY_FIELDS if model == label]
    named = set()
    for row in rows:
        for name in mapped:
            value = row["fields"].get(name)
            found = _ENVELOPE.match(value) if isinstance(value, str) else None
            if found:
                named.add(int(found[1]))
        for name in history:
            named.update(int(version) for version in _ENVELOPE.findall(json.dumps(row["fields"].get(name))))
    return named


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
