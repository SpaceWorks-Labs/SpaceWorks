"""Insert archived rows past the guards that judge a NEW row by today's state.

BEFORE INSERT triggers run row by row and cannot be deferred, so a restore needs two
things the rest of the application must never have (decision 2202), and one rule of order:

* ``restoring_space`` names the makerspace being restored in a transaction-local setting.
  Seven guards (``migrations/_space_restore_insert_guards.py``) accept a row of exactly
  that makerspace although its round has closed, its job is reported or its file expired.
  They keep every ownership and scope check. Nothing else may set it.
* ``DEFERRED_POINTERS`` are nullable keys whose guard demands that the target row exists,
  while the target can only be inserted afterwards (a submission and its latest snapshot
  point at each other). The row goes in without the pointer and one UPDATE sets it, which
  runs the same guard again. A row that points at its own table goes in parents first,
  because history rows refuse any later UPDATE.
* ``INSERT_AFTER`` names tables whose guard reads another table that no foreign key links
  to it, so ordering by foreign keys alone would insert them too early.
"""

from contextlib import contextmanager

from django.db import DatabaseError, connection

from .space_restore_plan import SpaceRestoreError

SETTING = "app.space_restore_makerspace_id"
DEFERRED_POINTERS = {
    "event_reimbursements.ReimbursementClaim": ("current_revision", "current_decision"),
    "events.EventStageForm": ("current_revision",),
    "events.HackathonSubmission": ("current_snapshot",),
    "events.StageFormAssignment": ("completed_response",),
    "events.StageFormResponse": ("current_submitted_revision",),
    "payments.EventPayoutObligation": ("current_revision",),
}
# A gallery shows only what its frozen snapshot holds.
SNAPSHOT_CONTENT = ("events.SnapshotAsset", "events.SnapshotLink")
INSERT_AFTER = {
    # A correction names the last check-in it cancels by number, not by foreign key.
    "events.EventAttendanceCorrection": ("events.EventCheckInEvent",),
    "events.GalleryConsentItem": SNAPSHOT_CONTENT,
    "events.GalleryEntryAsset": SNAPSHOT_CONTENT,
    "events.GalleryEntryLink": SNAPSHOT_CONTENT,
}


def insert_order(models):
    """``models`` (sorted by foreign key) with each ``INSERT_AFTER`` table behind those it reads."""
    ordered = [model for model in models if model._meta.label not in INSERT_AFTER]
    for model in models:
        first = INSERT_AFTER.get(model._meta.label)
        if first:
            behind = [index for index, other in enumerate(ordered) if other._meta.label in first]
            ordered.insert(max(behind, default=len(ordered) - 1) + 1, model)
    return ordered


@contextmanager
def restoring_space(makerspace_id):
    """Only ``apply_space_restore`` enters this, inside its own transaction.

    An error leaves the setting to the rollback, which discards it with the rows.
    """
    _set(str(makerspace_id))
    yield
    _set("")


def _set(value):
    with connection.cursor() as cursor:
        cursor.execute("SELECT set_config(%s, %s, true)", [SETTING, value])


class PointerDeferral:
    """Insert rows without their forward pointers, then set each with one UPDATE."""

    def __init__(self):
        self.pending = []

    def strip(self, model, record):
        names = [name for name in DEFERRED_POINTERS.get(model._meta.label, ())
                 if record["fields"].get(name) is not None]
        if not names:
            return record
        self.pending.append((model, record["pk"], {name: record["fields"][name] for name in names}))
        return {**record, "fields": {**record["fields"], **dict.fromkeys(names)}}

    def apply(self):
        quote = connection.ops.quote_name
        with connection.cursor() as cursor:
            for model, pk, pointers in self.pending:
                fields = [model._meta.get_field(name) for name in pointers]
                values = [field.get_db_prep_save(field.to_python(value), connection)
                          for field, value in zip(fields, pointers.values(), strict=True)]
                key = model._meta.pk
                try:
                    cursor.execute(
                        f"UPDATE {quote(model._meta.db_table)} SET "
                        + ", ".join(f"{quote(field.column)} = %s" for field in fields)
                        + f" WHERE {quote(key.column)} = %s",
                        [*values, key.get_db_prep_value(key.to_python(pk), connection)],
                    )
                except DatabaseError as exc:
                    raise SpaceRestoreError(
                        "integrity_check_failed", f"{model._meta.label} row {pk} cannot be restored: "
                        f"{str(exc).splitlines()[0][:240]}") from None


def parents_first(model, rows):
    """Order rows so that one pointing at its own table follows the row it points at."""
    names = [field.name for field in model._meta.concrete_fields
             if field.is_relation and field.related_model is model]
    if not names or len(rows) < 2:
        return rows
    waiting = {str(row["pk"]): row for row in rows}
    ordered = []
    for first in list(waiting):
        # A chain is walked with a list: an amendment chain may be longer than the stack.
        chain = [first]
        while chain:
            row = waiting.get(chain[-1])
            if row is None:
                chain.pop()
                continue
            parents = {str(row["fields"].get(name)) for name in names if row["fields"].get(name) is not None}
            ready = [parent for parent in sorted(parents) if parent in waiting and parent not in chain]
            if ready:
                chain.append(ready[0])
                continue
            ordered.append(waiting.pop(chain.pop()))
    return ordered
