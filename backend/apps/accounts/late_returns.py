"""Loans made without signing in that came back after their borrower's account was erased (aud-security-3-r5 F2).

The purge leaves the contact on a loan that is still out, because the space needs it to get its equipment back. Once
the loan is finished nothing else visits it for that person again, so this step of the daily purge job does.
"""

import logging
from contextlib import contextmanager

from django.db import transaction

from apps.accounts.account_deletion_discovery import _model
from apps.accounts.account_purge_scrub import scrub_tenant
from apps.accounts.address_ownership import OwnAddresses, accounts_that_left
from apps.accounts.address_records import _mark, _names_nobody, address_rows
from apps.accounts.address_table import ADDRESS_ONLY
from apps.accounts.models import User
from apps.audit import services as audit
from apps.backup.capture_managers import every_row
from apps.core.lock_order import lock_makerspace_rows
from apps.encryption.write_fence import lock_shared_pii_fences
from apps.operations.sweep_isolation import must_stop
from apps.tenant_migration.gate_runtime import fanout_tenant_write

logger = logging.getLogger(__name__)
#: The kinds whose contact the purge leaves until they are finished.
LENT = {label: kind for label, kind in ADDRESS_ONLY.items() if kind.unfinished is not None}


def _lent():
    """Without the kinds of a removed module: they have no table."""
    return [(label, kind) for label, kind in LENT.items() if _model(label) is not None]


def _finished(label):
    kind = LENT[label]
    return every_row(_model(label)).filter(_names_nobody(kind)).exclude(**{kind.address: ""}).exclude(kind.unfinished)


def _erased_borrowers(makerspace_id):
    """Erased accounts that once had one of these contacts confirmed; whether a loan is theirs is asked per loan.
    An account that only moved to another address keeps its loans as they are."""
    marks = set()
    for label, kind in _lent():
        rows = _finished(label).filter(**{f"{kind.space}_id": makerspace_id}).only(kind.space, kind.address)
        marks |= {_mark(getattr(row, kind.address)) for row in rows.iterator()}
    marks.discard(None)
    if not marks:
        return ()
    return User.objects.filter(pk__in=accounts_that_left(marks), account_purged_at__isnull=False).order_by("pk")


def _clear(user, makerspace_id):
    with transaction.atomic():
        lock_shared_pii_fences((makerspace_id,))
        space = lock_makerspace_rows((makerspace_id,), role="write", archived_cleanup=(makerspace_id,)).get()
        own = OwnAddresses(user)
        if any(address_rows(label, own, makerspace_id, erasing=True) for label in LENT):
            scrub_tenant(user, makerspace_id, username=user.username, own=own)
            audit.record(None, "account.tenant_identity_scrubbed", makerspace=space, target=user)


def clear_late_returns(counts):
    """Safe to repeat: a cleared loan has no contact left and is not read again."""
    if not User.objects.filter(account_purged_at__isnull=False).exists():
        return
    spaces = {pk for label, kind in _lent()
              for pk in _finished(label).order_by().values_list(f"{kind.space}_id", flat=True).distinct()}
    for tenant in sorted(spaces):
        with (_alone(tenant, counts),
              fanout_tenant_write(tenant, operation="account_purge", counts=counts) as allowed):
            if allowed:
                for user in _erased_borrowers(tenant):
                    with _alone(tenant, counts):
                        _clear(user, tenant)


@contextmanager
def _alone(tenant, counts):
    """One space or one account that fails must not keep the others from being cleared."""
    try:
        yield
    except Exception as exc:
        if must_stop(exc):
            raise
        counts["failed"] += 1
        logger.warning("account_late_return_failed", extra={"makerspace_id": tenant, "error_type": type(exc).__name__})
