"""Which versions of a space's data key are still needed: the one rule, for live rows and for backups.

A version is needed by whatever names it in an envelope: a mapped column, or the append-only
history of ``HISTORY_FIELDS``. ``reference_to`` asks the live tables; every caller that retires a
key asks it first, because a value under a disabled key cannot be read. The answer is the name of
the first place that still uses the version (never a value), the reason given for keeping it.

``envelopes_in`` finds the same places in rows taken from a backup. A kept one-space backup does not
stop a version from being disabled: key rows are never deleted and disabled ones are re-wrapped
too, so the version stays there for restoring until the last backup that needs it is gone.
A restore puts it back in use with ``key_reopen.reopen_versions`` (decision 2245).
"""
from django.apps import apps
from django.db.models import F, Func, TextField, Value
from django.db.models.functions import Cast

from .crypto import ENVELOPE_PREFIX
from .look_alikes import KeyHistory, can_be_typed, encryption_was_on, named_version
from .registry import fields_for_label, registered_labels

# Append-only JSON history that embeds envelopes. It is never re-encrypted, so the version that
# wrote it is still needed after the row's own column has moved on: (model, field, makerspace path).
HISTORY_FIELDS = (("events.EventAnswerDerivation", "source_history", "event__makerspace_id"),)
# A history entry is sealed for the column it came from; its reason has a name of its own.
HISTORY_SEALED_FOR = {"reason_envelope": "reopen_reason_envelope"}


def backup_labels():
    """Every record type whose archived rows can name a key version."""
    return tuple(dict.fromkeys((*registered_labels(), *(label for label, _name, _path in HISTORY_FIELDS))))


def envelopes_in(label, rows, history=KeyHistory()):
    """``(version, pk, field, envelope)`` for each value sealed in raw archived rows of one model.

    ``rows`` are ``{"pk": ..., "fields": {...}}``. ``field`` is the column name the value was sealed for.
    Typed text that no key of the space can have written (``history``) is left out.
    """
    mapped = fields_for_label(label)
    stored = [name for model, name, _path in HISTORY_FIELDS if model == label]
    for row in rows:
        fields = row["fields"]
        found = [(field.field_name, fields.get(field.field_name)) for field in mapped
                 if not history.never_sealed(field, fields.get(field.field_name))]
        for name in stored:
            found += [(HISTORY_SEALED_FOR.get(key, key), value) for key, value in _leaves(name, fields.get(name))]
        for name, value in found:
            version = named_version(value)
            if version is not None:
                yield version, row["pk"], name, value


def _leaves(key, value):
    """(nearest key, value) for every plain value inside stored JSON."""
    if isinstance(value, dict):
        for name, item in value.items():
            yield from _leaves(name, item)
    elif isinstance(value, list):
        for item in value:
            yield from _leaves(key, item)
    else:
        yield key, value


def reference_to(makerspace_id, version):
    """``"app.Model.field"`` still holding data under ``version``, or None when nothing does."""
    prefix = f"{ENVELOPE_PREFIX}{version}:"
    encrypted = encryption_was_on()
    for label in registered_labels():
        fields = fields_for_label(label)
        try:
            model = apps.get_model(label)
        except LookupError:
            return label  # its rows cannot be checked from here: in doubt, the key stays
        path = fields[0].makerspace_path.replace(".", "__")
        rows = model._base_manager.filter(**{path: makerspace_id})
        for field in fields:
            if not encrypted and can_be_typed(field):
                continue  # encryption was never on here, so whatever stands there is typed text
            if rows.filter(**{f"{field.field_name}__startswith": prefix}).exists():
                return f"{label}.{field.field_name}"
    for label, name, path in HISTORY_FIELDS:
        rows = apps.get_model(label)._base_manager.filter(**{path: makerspace_id})
        if rows.annotate(_history=Cast(name, TextField())).filter(_history__contains=prefix).exists():
            return f"{label}.{name}"
    return None


def named_in(field_name):
    """The key version written in an envelope (``pii:gcm:v1:<version>:...``), read by the database."""
    return Func(F(field_name), Value(":"), Value(4), function="SPLIT_PART", output_field=TextField())


def next_version(makerspace_id, latest):
    """The number for a space's next key: the first one after ``latest`` that no stored value names.

    A number that is taken by typed text stays without a key, which is what keeps that text readable
    as text (``look_alikes``). It also never gives a second key the number of a lost one.
    """
    taken = set()
    for label in registered_labels():
        fields = fields_for_label(label)
        try:
            model = apps.get_model(label)
        except LookupError:
            continue  # an app that is not installed has no rows to read
        rows = model._base_manager.filter(**{fields[0].makerspace_path.replace(".", "__"): makerspace_id})
        for field in fields:
            taken.update(rows.filter(**{f"{field.field_name}__startswith": ENVELOPE_PREFIX}).order_by()
                         .values_list(named_in(field.field_name), flat=True).distinct())
    version = latest + 1
    while str(version) in taken:
        version += 1
    return version
