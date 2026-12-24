"""Settle photos and receipts whose expiry started but did not finish (decision 2284).

A row left `expiring` answers with a dead link and makes every backup, dump and move of its space wait.
So this step runs before every retention sweep, also while expiry is switched off and in archived
spaces. A file that is still there goes back to normal; one hidden behind a delete marker is copied
back; only when no version of it is left does the row end as `expired`. Nothing here deletes a file:
that is the sweep's own work, so a photo a running sweep may still expire is left to that sweep.
"""
import logging
import uuid
from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.db.models import Q

from apps.audit import services as audit
from apps.backup.models import DeploymentRecoveryState
from apps.core.lock_order import lock_makerspace
from apps.makerspaces.models import Makerspace
from apps.space_controls.write_policy import retention_makerspaces
from apps.storage_capabilities.budget import log_traceback, raise_if_fenced

from . import storage
from .models import EvidenceObjectRetentionState as State
from .models import EvidencePhoto

logger = logging.getLogger(__name__)
LIMIT = 20  # a few storage checks each; the next run takes the rest


def _stuck(now):
    stale = now - timedelta(seconds=max(settings.EVIDENCE_URL_TTL_SECONDS, 60))
    return State.objects.filter(
        Q(claim_token__isnull=True) | Q(claimed_at__isnull=True) | Q(claimed_at__lte=stale),
        status=State.Status.EXPIRING)


def recover_interrupted_expiries(*, now):
    """Bounded; each space is entered through its own write gate. Returns how many rows were settled."""
    from apps.tenant_migration.gate_runtime import fanout_tenant_write
    if not DeploymentRecoveryState.objects.filter(pk=1, mode=DeploymentRecoveryState.Mode.NORMAL).exists():
        return 0
    free = getattr(settings, "SPACEWORKS_DEPLOYMENT_PROFILE", "full") == "free"
    left, settled, run_id = 5 if free else LIMIT, 0, uuid.uuid4()
    space_ids = _stuck(now).order_by("evidence__makerspace_id").values_list(
        "evidence__makerspace_id", flat=True).distinct()
    for makerspace in Makerspace.objects.filter(pk__in=list(space_ids)).order_by("pk"):
        with fanout_tenant_write(makerspace.pk, operation="evidence_object_expiry", counts={}) as admitted:
            if not admitted:
                continue
            tried, done = _settle_space(makerspace, now=now, run_id=run_id, limit=left)
        left, settled = left - tried, settled + done
        if left <= 0:
            break
    return settled


def _settle_space(makerspace, *, now, run_id, limit):
    from .retention_policy import effective_retention_days, eligible_objects
    from .services_retention import ExpiryClaim, _release
    days = effective_retention_days(makerspace.pk)
    cutoff = now - timedelta(days=days)
    rows = _stuck(now).filter(evidence__makerspace_id=makerspace.pk)
    if settings.EVIDENCE_OBJECT_EXPIRY_ENABLED and retention_makerspaces(
            Makerspace.objects.filter(pk=makerspace.pk)).exists():
        rows = rows.exclude(evidence__in=eligible_objects(makerspace.pk, cutoff))
    tried = done = 0
    # Failures get a new `updated_at`, so they go to the back of the line.
    for evidence_id in list(rows.order_by("updated_at", "pk").values_list("evidence_id", flat=True)[:limit]):
        tried += 1
        with transaction.atomic():
            lock_makerspace(makerspace.pk, role="write", no_key=True)
            photo = EvidencePhoto.objects.select_for_update().get(pk=evidence_id, makerspace_id=makerspace.pk)
            token = uuid.uuid4()
            if not State.objects.filter(pk__in=_stuck(now).filter(evidence_id=evidence_id).values("pk")).update(
                    claim_token=token, claimed_at=now):
                continue
        size = getattr(getattr(photo, "upload_finalization", None), "size_bytes", None) or photo.size_bytes or 0
        claim = ExpiryClaim(photo.pk, makerspace.pk, photo.object_key, token, size, days, cutoff)
        extra = {"evidence_id": photo.pk, "makerspace_id": makerspace.pk}
        try:
            _settle(claim, photo, run_id)
            done += 1
        except Exception as exc:  # one unreadable file never stops the others
            try:
                _release(claim, exc)
            except Exception as release_error:
                raise_if_fenced(release_error)
                logger.warning("evidence_recovery_release_failed", extra=extra, exc_info=log_traceback())
            raise_if_fenced(exc)
            logger.warning("evidence_recovery_failed", extra={**extra, "error_type": type(exc).__name__},
                           exc_info=log_traceback())
    return tried, done


def _settle(claim, photo, run_id):
    from .services_retention import _complete
    if _file_is_there(photo):
        _keep(claim, photo)
        return
    gone = {"final": "absent", "staging": "absent"}
    _complete(claim, size=claim.recorded_size, outcomes=gone, run_id=run_id)


def _file_is_there(photo):
    """Whether a file is left, after bringing the attached copy back when only an older one was."""
    final = photo.object_key
    staged = storage.staging_key(final)
    if storage.object_exists(final):
        return True
    # An upload nobody attached yet keeps its staging place: attaching it is what promotes it.
    unattached = photo.consumption_state == EvidencePhoto.ConsumptionState.UNCONSUMED
    if storage.object_exists(staged):
        if not unattached:
            storage.copy_object(staged, final)
        return True
    for key in (final, staged):
        version = storage.newest_version(key)
        if version is not None:
            storage.copy_object(key, key if unattached else final, version_id=version)
            return True
    return False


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
