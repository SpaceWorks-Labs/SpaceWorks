"""Where the receipt goes for something that has already happened and cannot be taken back.

A bulk run has changed its rows, a test mail has left: the space may be paused, archived or frozen for a copy
before the closing audit row is written. That row says what happened; it is not a new change of the space, so a
paused, read-only or archived space still gets it. While the space's own rows must stay still (a backup, dump or
move is running, or the space has moved away), or when the space is gone, the platform's log keeps the row.
"""
from contextlib import contextmanager
from typing import NamedTuple

from django.db import transaction

from apps.core.lock_order import lock_makerspace_rows


class Receipt(NamedTuple):
    space: object  # the locked space that owns the audit row; None: the platform's log
    is_open: bool  # False: only the receipt may be written, no setting of the space


@contextmanager
def closing_receipt(makerspace_id):
    """One transaction for the closing audit row, with the space held as far as its state allows."""
    from rest_framework.exceptions import NotFound

    from apps.space_controls.errors import SpaceReadOnly, SpaceSuspended
    from apps.tenant_migration.gate_errors import SourceMigrationGateError

    with transaction.atomic():
        try:
            receipt = Receipt(lock_makerspace_rows((makerspace_id,), role="write", no_key=True).get(), True)
        except (NotFound, SpaceReadOnly, SpaceSuspended):  # the source gate answers first, so nothing is copying
            receipt = Receipt(lock_makerspace_rows((makerspace_id,), role="lock_only", no_key=True).first(), False)
        except SourceMigrationGateError:
            receipt = Receipt(None, False)
        yield receipt
