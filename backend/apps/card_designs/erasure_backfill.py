"""Clean the ID cards of accounts erased before card erasure existed (decision 2231).

Safe to repeat: a card with a `card.holder_erased` audit row is left alone, so a second run
adds nothing. Every space the person had a card in is covered, archived ones included.
"""
import logging

from django.db import transaction
from django.db.models import Q

from apps.accounts.account_deletion_discovery import alias_tenant_ids, aliases
from apps.accounts.models import User
from apps.accounts.models_account_purge import AccountPurgeProgress
from apps.audit.models import AuditLog
from apps.core.lock_order import lock_makerspace_rows
from apps.encryption.write_fence import lock_shared_pii_fences
from apps.tenant_migration.gate_runtime import fanout_tenant_write

from .erasure import erase_card
from .holders import erasures

logger = logging.getLogger(__name__)


def erased_accounts():
    return User.objects.filter(deletion_requested_at__isnull=False).filter(
        Q(account_purged_at__isnull=False) | Q(accountpurgeprogress__done_at__isnull=False),
    ).distinct().order_by("pk")


def _spaces(user):
    done = AccountPurgeProgress.objects.filter(user=user, done_at__isnull=False).values_list("makerspace_id", flat=True)
    return sorted(set(done) | set(alias_tenant_ids(user)))


def _was_erased(kind, card):
    return AuditLog.objects.filter(action="card.holder_erased", makerspace_id=card.makerspace_id,
                                   meta__card_id=card.pk, meta__holder_kind=kind).exists()


def _clean_space(accounts, makerspace_id):
    cleaned = 0
    with transaction.atomic():
        lock_shared_pii_fences((makerspace_id,))
        lock_makerspace_rows((makerspace_id,), role="write", archived_cleanup=(makerspace_id,)).get()
        for kind, erasure in sorted(erasures().items()):
            for account in accounts:  # the person and every account merged into them
                rows = erasure.owned(account.pk, makerspace_id).select_for_update(of=("self",)).order_by("pk")
                for card in rows:
                    if not _was_erased(kind, card):
                        erase_card(kind, erasure, card)
                        cleaned += 1
    return cleaned


def clean_erased_accounts():
    """-> counts only: no names, addresses or account ids."""
    counts = {"accounts": 0, "spaces": 0, "cards": 0, "failed": 0, "skipped": 0}
    for user in erased_accounts().iterator():
        touched = False
        for makerspace_id in _spaces(user):
            cards = 0
            try:
                with fanout_tenant_write(makerspace_id, operation="account_purge", counts=counts) as allowed:
                    if allowed:
                        cards = _clean_space(aliases(user), makerspace_id)
            except Exception as exc:  # one space's storage failure must not stop the rest; rerun retries it
                counts["failed"] += 1
                logger.warning("card_erasure_backfill_failed",
                               extra={"makerspace_id": makerspace_id, "error_type": type(exc).__name__})
                continue
            if cards:
                touched = True
                counts["spaces"] += 1
                counts["cards"] += cards
        counts["accounts"] += touched
    return counts
