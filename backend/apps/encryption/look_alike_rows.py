"""The one moment at which old look-alike text can be settled for good: before encryption is first on.

Until a search key is bound, no column a person writes can hold an encrypted value, so whatever looks
like one is typed text. Afterwards text that names a key version the space already has (finance keys
exist without encryption) could not be told from a damaged value. So it gets one leading space here.
"""
from django.apps import apps
from django.core.management.base import CommandError
from django.db import DatabaseError, transaction

from .crypto import ENVELOPE_PREFIX, PiiMalformedEnvelope, PiiUnavailable, decrypt, parse_envelope
from .key_reopen import _dek
from .look_alikes import can_be_typed, neutral
from .models import MakerspaceEncryptionKey
from .registry import all_fields


def settle_before_encryption():
    """``(changed, places left)``. A value that does open is a real one and stays as it is."""
    keys = {(row.makerspace_id, row.version): row for row in MakerspaceEncryptionKey.objects.all()}
    changed, left = 0, []
    for field in all_fields():
        if not keys or not can_be_typed(field):
            continue
        rows = apps.get_model(field.model_label)._base_manager.filter(
            **{f"{field.field_name}__startswith": ENVELOPE_PREFIX})
        path = field.makerspace_path.replace(".", "__")
        for pk, owner, raw in rows.order_by("pk").values_list("pk", path, field.field_name):
            try:
                key = keys.get((owner, parse_envelope(raw)[0]))
            except PiiMalformedEnvelope:
                key = None
            if key is None or _opens(key, rows.model, pk, field.field_name, raw):
                continue  # text that stays recognisable as text, or a real value
            try:
                with transaction.atomic():
                    rows.filter(pk=pk).update(**{field.field_name: neutral(raw)})
                changed += 1
            except DatabaseError:  # an append-only record, or a column with no room for one more character
                left.append(f"{field.model_label}.{field.field_name} id {pk}")
    return changed, left


def _opens(key, model, pk, name, raw):
    dek = _dek(key)
    if dek is None:
        raise CommandError("A stored key cannot be opened. Set the master key it was made with, then bind again.")
    try:
        decrypt(raw, dek, makerspace_id=key.makerspace_id, table=model._meta.db_table, pk=pk, field=name)
    except PiiUnavailable:
        return False
    return True
