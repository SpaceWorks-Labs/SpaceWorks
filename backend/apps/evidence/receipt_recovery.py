"""Finish ledger receipts whose expiry was interrupted (backend-B24-r2).

A ledger receipt no longer expires (decision 2209), so the sweep never picks up one that an older,
crashed sweep left `expiring`. Such a row answered with a dead link and made every backup, dump and
move of its space wait for ever. While the file is still there the receipt simply lives on; when it is
gone the row ends as `expired`, as the old sweep would have done.
"""
import logging
import uuid
from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.db.models import Exists, OuterRef, Q

from apps.audit import services as audit
from apps.core.lock_order import lock_makerspace
from apps.storage_capabilities.budget import log_traceback, raise_if_fenced

from . import storage
from .models import EvidenceObjectRetentionState as State
from .models import EvidencePhoto

logger = logging.getLogger(__name__)
LIMIT = 20  # two storage checks each; the next sweep takes the rest


def _stuck(makerspace_id, now):
    from apps.payments.models import LedgerEntry
    stale = now - timedelta(seconds=max(settings.EVIDENCE_URL_TTL_SECONDS, 60))
    return State.objects.filter(
        Exists(LedgerEntry.objects.filter(receipt_id=OuterRef("evidence_id"))),
        Q(claim_token__isnull=True) | Q(claimed_at__isnull=True) | Q(claimed_at__lte=stale),
        evidence__makerspace_id=makerspace_id, status=State.Status.EXPIRING)


def settle_stuck_receipts(makerspace, *, now, run_id):
    from .retention_policy import effective_retention_days
    from .services_retention import ExpiryClaim, _complete, _release
    days = effective_retention_days(makerspace.pk)
    for evidence_id in list(_stuck(makerspace.pk, now).order_by("pk").values_list("evidence_id", flat=True)[:LIMIT]):
        with transaction.atomic():
            lock_makerspace(makerspace.pk, role="write", no_key=True)
            photo = EvidencePhoto.objects.select_for_update().get(pk=evidence_id, makerspace_id=makerspace.pk)
            token = uuid.uuid4()
            if not State.objects.filter(pk__in=_stuck(makerspace.pk, now).filter(
                    evidence_id=evidence_id).values("pk")).update(claim_token=token, claimed_at=now):
                continue
        claim = ExpiryClaim(photo.pk, makerspace.pk, photo.object_key, token, photo.size_bytes or 0, days,
                            now - timedelta(days=days))
        try:
            if _file_is_there(photo.object_key):
                _keep(claim, photo)
                continue
            # Expired means both keys are confirmed empty, older versions included (docs/INVARIANTS.md).
            outcomes = {name: storage.delete_object_strict(key) for name, key in (
                ("final", photo.object_key), ("staging", storage.staging_key(photo.object_key)))}
            _complete(claim, size=claim.recorded_size, outcomes=outcomes, run_id=run_id)
        except Exception as exc:  # one unreadable receipt never stops the sweep
            _release(claim, exc)
            raise_if_fenced(exc)
            logger.warning("evidence_stuck_receipt_failed", extra={
                "evidence_id": photo.pk, "error_type": type(exc).__name__}, exc_info=log_traceback())


def _file_is_there(object_key):
    if storage.object_exists(object_key):
        return True
    staged = storage.staging_key(object_key)
    if not storage.object_exists(staged):
        return False
    storage.copy_object(staged, object_key)  # the old sweep stopped between the two deletions
    return True


def _keep(claim, photo):
    from apps.integrations.operation_failure_hooks import evidence as observe_cleanup
    with transaction.atomic():
        lock_makerspace(claim.makerspace_id, role="write", no_key=True)
        state = State.objects.select_for_update().filter(
            evidence_id=claim.evidence_id, claim_token=claim.token, status=State.Status.EXPIRING).first()
        if state is not None:
            observe_cleanup(state, photo.makerspace, recovered=True)
            state.delete()  # no state row means a live file: that is what every reader checks
            audit.record(None, "evidence.receipt_expiry_cancelled", makerspace=photo.makerspace, target=photo)
