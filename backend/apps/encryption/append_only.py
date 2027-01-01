"""Encrypt the protected text of records nothing else may change (decision 2450).

These records refuse a later save, or a database trigger refuses to change their text, or both. The
one way in is narrow: the transaction names a single row in ``ROW_SETTING``, and the trigger
(``pii_backfill_row_allowed``) then lets only protected text of that row go from plain text to an
encrypted value. Everybody else meets the same refusals as before.
"""
from functools import reduce
from operator import or_

from django.apps import apps
from django.db import DatabaseError, connection, transaction
from django.db.models import Q

from .blind_index import upsert_index
from .crypto import ENVELOPE_PREFIX, PiiUnavailable, encrypt, is_envelope
from .look_alikes import keys_loader, open_value
from .maintenance import write_legacy_values
from .preparation import prepared_keys
from .registry import fields_for, fields_for_label, makerspace_id_for

APPEND_ONLY_LABELS = frozenset({
    "bookings.BookingDepartureEvent", "events.AdmissionStageReview", "events.EventAttendanceCertificate",
    "events.EventBroadcast", "events.EventFeedbackResponse", "machines.MachineUsageEntry",
})
ROW_SETTING = "app.pii_backfill_row"
# Once encrypted, their triggers never let the text go back to plain text.
ONE_WAY_LABELS = APPEND_ONLY_LABELS - {"bookings.BookingDepartureEvent", "events.AdmissionStageReview"}


def one_way_records():
    """``{label: rows}`` of the whole server that cannot be decrypted any more."""
    found = {}
    for label in sorted(ONE_WAY_LABELS):
        rows = apps.get_model(label)._base_manager.filter(reduce(or_, (
            Q(**{f"{field.field_name}__startswith": ENVELOPE_PREFIX}) for field in fields_for_label(label))))
        if label == "events.EventBroadcast":  # its trigger guards composer messages only, and not their drafts
            rows = rows.filter(render_schema_version=2).exclude(status="draft", confirmed_preview__isnull=True)
        if count := rows.count():
            found[label] = count
    return found


class NotReadableAgain(PiiUnavailable):
    """An encrypted value that does not open to the text it was made from. Nothing was written."""

    def __init__(self, row, field):
        super().__init__(f"{row._meta.label} id {row.pk}: the encrypted {field.field_name} does not open to the same "
                         "text. Nothing of this record was changed.")


def _check_opens_again(row, field, raw, sealed, keys):
    """The trigger sees only the form of a value, and there is no way back: open it as every reader will."""
    try:
        same = open_value(row, field, sealed, keys_loader(keys)) == (raw, True)
    except PiiUnavailable:
        same = False
    if not same:
        raise NotReadableAgain(row, field)


def encrypt_append_only(row, history):
    """Encrypt what is still plain text in one locked row.

    False when the database kept typed text that has the exact form of an encrypted value: no trigger
    can tell the two apart, so the row stays as it is and the command names it.
    """
    if row._meta.label not in APPEND_ONLY_LABELS:
        raise ValueError("Only registered append-only records are encrypted this way.")
    stored = [(field, row.__dict__.get(field.field_name)) for field in fields_for(row)]
    plain = [(field, raw) for field, raw in stored
             if raw not in (None, "") and (not is_envelope(raw) or history.never_sealed(field, raw))]
    if not plain:
        return True
    tenant_id = makerspace_id_for(row, plain[0][0])
    active, keys = prepared_keys(tenant_id)
    values = {field.field_name: encrypt(
        raw.encode("utf-8"), keys[active.version], key_version=active.version, makerspace_id=tenant_id,
        table=row._meta.db_table, pk=row.pk, field=field.field_name) for field, raw in plain}
    for field, raw in plain:
        _check_opens_again(row, field, raw, values[field.field_name], keys)
    try:
        with transaction.atomic(), connection.cursor() as cursor:
            cursor.execute("SELECT set_config(%s, %s, true)", [ROW_SETTING, f"{row._meta.db_table}:{row.pk}"])
            write_legacy_values(row, values, operation_kind="enable_transition")
            cursor.execute("SELECT set_config(%s, '', true)", [ROW_SETTING])
            for field, raw in plain:
                upsert_index(row, field, raw)
    except DatabaseError:
        if any(is_envelope(raw) for _, raw in plain):
            return False
        raise
    return True
