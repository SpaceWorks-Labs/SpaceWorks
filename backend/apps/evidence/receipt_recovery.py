"""Settle photos and receipts whose expiry started but did not finish (decision 2284).

A row left `expiring` answers with a dead link and makes every backup, dump and move of its space wait.
So this step runs before every retention sweep, also while expiry is switched off and in archived
spaces. A file that is still there goes back to normal; one hidden behind a delete marker is copied
back; only when no version of it is left does the row end as `expired`. Nothing here deletes a file:
that is the sweep's own work, so a photo a running sweep may still expire is left to that sweep.

A leftover staging file replaces the accepted photo only when it is proven to be that very file.

A file that fails these checks (not an image, wrong size, not the accepted one) fails at every run. After
`TRIES` refusals the row ends as `unusable`: staff see the reason on the record, the stored file stays
where it is, and backups and moves go on without it. A storage error is not a refusal: it is retried.
"""
import logging
import re
import uuid
from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.db.models import Q

from apps.audit import services as audit
from apps.backup.models import DeploymentRecoveryState
from apps.core.lock_order import lock_makerspace_rows
from apps.makerspaces.models import Makerspace
from apps.space_controls.write_policy import retention_makerspaces
from apps.storage_capabilities import CapabilityError
from apps.storage_capabilities.budget import log_traceback, raise_if_fenced

from . import storage
from .models import EvidenceObjectRetentionState as State
from .models import EvidencePhoto

logger = logging.getLogger(__name__)
LIMIT = 20  # a few storage checks each; the next run takes the rest
TRIES = 3
REFUSED = re.compile(r"refused:(\d+):")  # how often, kept in `last_error` between two runs


def _stuck(now):
    stale = now - timedelta(seconds=max(settings.EVIDENCE_URL_TTL_SECONDS, 60))
    return State.objects.filter(
        Q(claim_token__isnull=True) | Q(claimed_at__isnull=True) | Q(claimed_at__lte=stale),
        status=State.Status.EXPIRING)


def lock_space(pk):
    """The write lock for ending a started expiry: an archived space has to finish it too."""
    return lock_makerspace_rows((pk,), role="write", no_key=True, archived_cleanup=(pk,)).get()


def recover_interrupted_expiries(*, now):
    """Bounded; each space is entered through its own write gate. Returns how many rows were settled."""
    from apps.operations.cloud_jobs.rotation import take
    from apps.tenant_migration.gate_runtime import fanout_tenant_write
    if not DeploymentRecoveryState.objects.filter(pk=1, mode=DeploymentRecoveryState.Mode.NORMAL).exists():
        return 0
    free = getattr(settings, "SPACEWORKS_DEPLOYMENT_PROFILE", "full") == "free"
    left, settled, run_id = 5 if free else LIMIT, 0, uuid.uuid4()
    waiting = Makerspace.objects.filter(pk__in=_stuck(now).values("evidence__makerspace_id"))
    # Spaces take turns, and each one visited may try at least one file: files that fail in one
    # space never use up the run of another.
    turn = take(waiting, "evidence-recovery", left)
    spaces = waiting.in_bulk(turn)
    for index, pk in enumerate(turn):
        makerspace = spaces.get(pk)
        if makerspace is None:
            continue
        try:
            with fanout_tenant_write(makerspace.pk, operation="evidence_object_expiry", counts={}) as admitted:
                if not admitted:
                    continue
                tried, done = _settle_space(makerspace, now=now, run_id=run_id,
                                            limit=max(1, left // (len(turn) - index)))
        except Exception as exc:  # one failing space never stops the others, nor the expiry after this
            raise_if_fenced(exc)
            logger.warning("evidence_recovery_space_failed", exc_info=log_traceback(),
                           extra={"makerspace_id": makerspace.pk, "error_type": type(exc).__name__})
            continue
        left, settled = left - tried, settled + done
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
            lock_space(makerspace.pk)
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
                reason = _refusal(exc)
                if reason is None:
                    _release(claim, exc)
                else:
                    _refuse(claim, photo, reason)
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
    if photo.consumption_state == EvidencePhoto.ConsumptionState.UNCONSUMED:
        # An upload nobody attached yet keeps its staging place: attaching it is what promotes it.
        if storage.object_exists(staged):
            return True
        for key in (final, staged):
            version = storage.newest_version(key)
            if version is not None:
                storage.copy_object(key, key, version_id=version["VersionId"], exact_bytes=_accepted_size(photo))
                return True
        return False
    # Uploads never write the final key, so every version of it is the accepted file. Without a recorded
    # size (older photos, photos of a moved space) its own size counts, never today's limit (decision 2309).
    version = storage.newest_version(final)
    if version is not None:
        storage.copy_object(final, final, version_id=version["VersionId"],
                            exact_bytes=_accepted_size(photo) or version["Size"])
        return True
    found, version = _accepted_staging(photo, staged)
    if found:
        storage.copy_object(staged, final, version_id=version, exact_bytes=_accepted_size(photo))
    return found


def _accepted_staging(photo, staged):
    """(found, version): the staging key stays writable while its upload link lives, so its file has to prove itself."""
    accepted = _accepted_test(photo)
    head = storage.object_head(staged)
    if head is not None and accepted(head["ContentLength"], head.get("LastModified")):
        return True, None
    version = storage.newest_version(staged, accept=lambda row: accepted(row["Size"], row["LastModified"]))
    if version is not None:
        return True, version["VersionId"]
    if head is not None or storage.newest_version(staged) is not None:
        raise storage.EvidenceObjectValidationError("not_accepted", "The staged file is not proven to be the accepted one.")
    return False, None


def staging_may_be_shown(photo):
    """Readers: while a row is still `expiring`, a staging file needs the proof the recovery asks for."""
    state = getattr(photo, "object_retention_state", None)
    if (state is None or state.status != State.Status.EXPIRING
            or photo.consumption_state == EvidencePhoto.ConsumptionState.UNCONSUMED):
        return True
    head = storage.object_head(storage.staging_key(photo.object_key))
    return head is not None and _accepted_test(photo)(head["ContentLength"], head.get("LastModified"))


def _accepted_test(photo):
    """The accepted file has the recorded size and was there before its acceptance was recorded."""
    record = getattr(photo, "upload_finalization", None)
    if record is None or record.status != "finalized" or not record.size_bytes:
        return lambda size, written: False
    return lambda size, written: size == record.size_bytes and written is not None and written <= record.updated_at


def _accepted_size(photo):
    """The size recorded when the file was accepted: it stays good when a limit is lowered later."""
    record = getattr(photo, "upload_finalization", None)
    return record.size_bytes if record is not None and record.status == "finalized" else None


def _refusal(exc):
    """The reason when the file itself failed a check; None for a storage error, which is retried."""
    if isinstance(exc, storage.EvidenceObjectValidationError):
        return exc.code
    cause = exc.__cause__  # `copy_object` wraps what the storage layer refuses
    if isinstance(cause, CapabilityError) and cause.code == "storage_promotion_size_invalid":
        return "size_invalid"
    return None


def _refuse(claim, photo, reason):
    from apps.integrations.operation_failure_hooks import evidence as observe_cleanup
    with transaction.atomic():
        lock_space(claim.makerspace_id)
        state = State.objects.select_for_update().filter(
            evidence_id=claim.evidence_id, claim_token=claim.token, status=State.Status.EXPIRING).first()
        if state is None:
            return
        before = REFUSED.match(state.last_error)
        tries = int(before[1]) + 1 if before else 1
        final = tries >= TRIES
        state.claim_token = state.claimed_at = None
        state.last_error = reason if final else f"refused:{tries}:{reason}"
        if final:
            state.status = State.Status.UNUSABLE
        state.save(update_fields=("status", "claim_token", "claimed_at", "last_error", "updated_at"))
        observe_cleanup(state, photo.makerspace, recovered=final)
        if final:
            audit.record(None, "evidence.file_unusable", makerspace=photo.makerspace, target=photo,
                         meta={"reason": reason})


def _keep(claim, photo):
    from apps.integrations.operation_failure_hooks import evidence as observe_cleanup
    with transaction.atomic():
        lock_space(claim.makerspace_id)
        state = State.objects.select_for_update().filter(
            evidence_id=claim.evidence_id, claim_token=claim.token, status=State.Status.EXPIRING).first()
        if state is not None:
            observe_cleanup(state, photo.makerspace, recovered=True)
            state.delete()  # no state row means a live file: that is what every reader checks
            audit.record(None, "evidence.receipt_expiry_cancelled", makerspace=photo.makerspace, target=photo)
