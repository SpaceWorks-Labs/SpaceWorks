"""Run one chunk of a card job: lease, check switches, work, record progress (#133).

Each call processes at most one chunk (50 cards) and returns whether work remains, so
a full server re-dispatches the next chunk and a free-profile tick resumes it. A
chunk that raises is retried up to 3 times before the job fails. Cancelling between
chunks stops the job; switching the governing feature off cancels it.
"""
import logging
from datetime import timedelta

from django.db import transaction
from django.utils import timezone

from apps.core.lock_order import lock_makerspaces
from apps.audit import services as audit

from . import batch_cards, job_split
from .holders import registered
from .jobs import RESULT_TTL, STAFF_KINDS, holder_kind, needs_staff_authority, requester_can_manage
from .models import CardJob

logger = logging.getLogger(__name__)
LEASE = timedelta(minutes=5)
MAX_ATTEMPTS = 3
DIRECT_RESULT_TYPES = {
    CardJob.Kind.PHOTO_CLEANUP: "image/png",
    CardJob.Kind.WALLET_ISSUE: "application/vnd.apple.pkpass",
}


def _claim(job_id):
    from rest_framework.exceptions import NotFound
    from apps.core.lock_order import lock_audited_rows
    from apps.tenant_migration.gate_errors import SourceMigrationGateClosed

    with transaction.atomic():
        try:
            job = lock_audited_rows(CardJob.objects.filter(pk=job_id), role="write", skip_locked=True).first()
        except (NotFound, SourceMigrationGateClosed):
            return None
        now = timezone.now()
        if job is None or job.finished or (job.lease_until and job.lease_until > now):
            return None
        job.lease_until = now + LEASE
        if job.state == CardJob.State.QUEUED:
            job.state, job.started_at = CardJob.State.RUNNING, now
        # The attempt is counted when it starts: a worker that is killed never reaches an `except`.
        exhausted = job.attempts >= MAX_ATTEMPTS
        if not exhausted:
            job.attempts += 1
        job.save(update_fields=["lease_until", "state", "started_at", "attempts"])
        if exhausted:
            if _finish(job, CardJob.State.FAILED, error="worker_lost"):
                from .job_outputs import discard_parts
                transaction.on_commit(lambda: discard_parts(job.pk), robust=True)
            return None
        return job


@transaction.atomic
def _finish(job, state, *, error="", result=None):
    lock_makerspaces((job.makerspace_id,), role="write")
    values = {"state": state, "finished_at": timezone.now(), "lease_until": None,
              "error_code": error, "attempts": job.attempts}
    if result:
        key, size, content_type = result
        values |= {"result_key": key, "result_size": size, "result_content_type": content_type,
                   "result_expires_at": timezone.now() + RESULT_TTL}
    updated = CardJob.objects.filter(pk=job.pk, state=CardJob.State.RUNNING, lease_until=job.lease_until).update(**values)
    if not updated:
        return False
    if state == CardJob.State.SUCCEEDED:
        audit.record(None, "card_job.succeeded", makerspace=job.makerspace, target=job,
                     meta={"job_id": job.pk, "kind": job.kind, "done": job.done, "failed": job.failed,
                           "capped": job.params.get("capped", 0), "revoked_skips": job.params.get("revoked_skips", 0)})
    elif state == CardJob.State.FAILED:
        audit.record(None, "card_job.failed", makerspace=job.makerspace, target=job,
                     meta={"job_id": job.pk, "kind": job.kind, "done": job.done, "failed": job.failed,
                           "capped": job.params.get("capped", 0), "revoked_skips": job.params.get("revoked_skips", 0)})
    else:
        audit.record(None, "card_job.cancelled", makerspace=job.makerspace, target=job,
                     meta={"job_id": job.pk, "kind": job.kind, "done": job.done, "failed": job.failed, "error": error})
    if state == CardJob.State.SUCCEEDED:
        job_split.continue_job(job)
    from .notifications import job_finished
    transaction.on_commit(lambda: job_finished(job.pk), robust=True)
    return True


def _switched_on(job, kind):
    from .switches import ends_a_wallet_pass, scope_enabled
    return kind in registered() and (scope_enabled(job) or ends_a_wallet_pass(job, kind))


def _cards(job, kind, ids, *, count_skips=False):
    skipped = [] if job.kind in STAFF_KINDS and not job.params.get("include_revoked") else None
    cards = batch_cards.load(kind, job.makerspace_id, ids, scope_id=job.scope_id, scoped=job.kind in STAFF_KINDS,
                            skip_revoked=skipped)
    if count_skips and skipped:
        job.params["revoked_skips"] = job.params.get("revoked_skips", 0) + len(skipped)
    return cards


def _do_chunk(job, kind, batch):
    from . import job_outputs
    if job.kind in ("bulk_sheet", "bulk_per_person", "zip"):
        cards = _cards(job, kind, batch, count_skips=True)
        data, content_type, failed = job_outputs.render_chunk(job, kind, cards)
        if data and not job_split.fits(job, data):
            return 0, 0
        if data:
            job.parts = [*job.parts, job_outputs.store_part(job, len(job.parts), data, content_type)]
            if job.params.get("receipts_on_success"):
                skipped = set(failed)
                job.params["rendered_cards"] = [*job.params.get("rendered_cards", ()),
                    *({"id": card.pk, "role": card.role} for card in cards if card.pk not in skipped)]
        return len(cards) - len(failed), len(failed) + len(batch) - len(cards)
    if job.kind == "email":
        from .email import card_email_outcome

        outcomes = [card_email_outcome(kind, card, actor=job.requested_by, explicit=job.params.get("explicit", False))
                    for card in _cards(job, kind, batch, count_skips=True)]
        job.params["capped"] = job.params.get("capped", 0) + outcomes.count("capped")
        sent = outcomes.count("queued")
        return sent, len(batch) - sent
    if job.kind == CardJob.Kind.PROGRAMME_INVITES:
        from apps.id_programmes.invites import send_invites
        counts = send_invites(job.makerspace_id, job.scope_id, batch, import_id=job.params.get("import_id"))
        sent = counts.get("sent", 0)
        for key, name in (("capped", "daily_cap"), ("unconfirmed", "unconfirmed")):
            job.params[key] = job.params.get(key, 0) + counts.get(name, 0)
        return sent, len(batch) - sent
    if job.kind == "wallet_update":
        from .wallet.service import refresh
        for card in _cards(job, kind, batch):
            refresh(kind, card)
        return len(batch), 0
    if job.kind == "photo_cleanup":
        from .photo_cleanup import run_cleanup
        return (1, 0) if run_cleanup(job) else (0, 1)
    if job.kind == "wallet_issue":
        from .wallet.service import issue_from_job
        return (1, 0) if issue_from_job(job) else (0, 1)
    return 0, len(batch)


def run_chunk(job_id):
    """-> True when this worker releases the job for another chunk."""
    job = _claim(job_id)
    if job is None:
        return False
    claimed_lease = job.lease_until
    kind = holder_kind(job)
    if not _switched_on(job, kind):
        _finish(job, CardJob.State.CANCELLED, error="switched_off")
        return False
    if job.scope == "event" and job.kind in STAFF_KINDS:
        from apps.events.id_cards import LIVE_EVENT_STATUSES
        from apps.events.models import Event

        if not Event.objects.filter(pk=job.scope_id, makerspace_id=job.makerspace_id,
                                    status__in=LIVE_EVENT_STATUSES).exists():
            if _finish(job, CardJob.State.CANCELLED, error="event_unavailable"):
                from .job_outputs import discard_parts
                transaction.on_commit(lambda: discard_parts(job.pk), robust=True)
            return False
    if needs_staff_authority(job) and not requester_can_manage(job):
        if _finish(job, CardJob.State.CANCELLED, error="requester_revoked"):
            from .job_outputs import discard_parts
            transaction.on_commit(lambda: discard_parts(job.pk), robust=True)
        return False
    try:
        batch = _batch(job, kind)
        if batch:
            if job.kind == "wallet_issue":
                from .wallet.prepare import prepare_pass
                job.prepared_pass = prepare_pass(job)  # the pass file is stored before the space lock
            process = _process_direct_chunk if job.kind in DIRECT_RESULT_TYPES else _process_chunk
            if not process(job, kind, batch, claimed_lease):
                return False
        return _complete_or_release(job, claimed_lease)
    except job_split.ResultTooLarge:
        return _stop(job, "result_too_large")
    except Exception:
        logger.warning("card_job_chunk_failed", extra={"job_id": job.pk, "kind": job.kind})
        job.attempts = max(job.attempts, 1)  # a finished chunk reset the count; this failure still counts
        if job.attempts >= MAX_ATTEMPTS:
            return _stop(job, "chunk_failed")
        updated = _update_owned(job, claimed_lease, attempts=job.attempts, lease_until=None)
        return bool(updated)


def _stop(job, error):
    """Fail the job for good and drop its parts. -> False: nothing is left to run."""
    if _finish(job, CardJob.State.FAILED, error=error):
        from .job_outputs import discard_parts
        transaction.on_commit(lambda: discard_parts(job.pk), robust=True)
    return False


@transaction.atomic
def _update_owned(job, lease, **changes):
    lock_makerspaces((job.makerspace_id,), role="write")
    return CardJob.objects.filter(
        pk=job.pk, makerspace_id=job.makerspace_id, state=CardJob.State.RUNNING, lease_until=lease,
    ).update(**changes)


def _process_chunk(job, kind, batch, claimed_lease):
    previous_parts = tuple(job.parts)
    done, failed = _do_chunk(job, kind, batch)
    job.done, job.failed, job.attempts = job.done + done, job.failed + failed, 0
    updated = False
    try:
        updated = _update_owned(job, claimed_lease,
            done=job.done, failed=job.failed, total=job.total, attempts=job.attempts, parts=job.parts,
            params=job.params)  # total with split_at: a retry after a failed finish must not render past it
    finally:
        if not updated and job.parts and job.parts[-1] not in previous_parts:
            from .job_outputs import discard_part
            discard_part(job.parts[-1])
    return bool(updated)


@transaction.atomic
def _process_direct_chunk(job, kind, batch, claimed_lease):
    # These producers use fixed object keys. Hold the lease row through the
    # upload and progress write so a takeover cannot reuse the same key.
    from apps.tenant_migration.gate_runtime import assert_write_allowed
    assert_write_allowed(job.makerspace_id)
    # Wallet issuance also updates tenant-owned quota and needs the stronger lock.
    lock_makerspaces((job.makerspace_id,), role="write", serialize=job.kind == CardJob.Kind.WALLET_ISSUE)
    owned = CardJob.objects.select_for_update().filter(
        pk=job.pk, state=CardJob.State.RUNNING, lease_until=claimed_lease)
    if not owned.exists():
        return False
    return _process_chunk(job, kind, batch, claimed_lease)


def _batch(job, kind):
    from .job_outputs import CHUNK, chunk_size
    if job.params.get("split_at") is not None:
        return []  # the rest belongs to the next job; only finishing is left
    size = 25 if job.kind == CardJob.Kind.PROGRAMME_INVITES else CHUNK
    if job.kind == "bulk_sheet" and job.done + job.failed < job.total:
        head = _cards(job, kind, job.targets[:1])
        if head:
            from .cards import document_for
            size = chunk_size(job, document_for(kind, head[0]))
    position = job.done + job.failed
    return job.targets[position:position + size]


def _complete_or_release(job, claimed_lease):
    job.refresh_from_db(fields=["state"])
    if job.state == CardJob.State.CANCELLED:
        return False
    owned = CardJob.objects.filter(pk=job.pk, state=CardJob.State.RUNNING, lease_until=claimed_lease)
    if job.done + job.failed < job.total:
        return bool(_update_owned(job, claimed_lease, lease_until=None))
    result = None
    if job.kind in DIRECT_RESULT_TYPES and job.parts:
        # A single built object (a cleaned photo, a pass) is the result as it is.
        result = (job.parts[0], 0, DIRECT_RESULT_TYPES[job.kind])
        with transaction.atomic():
            lock_makerspaces((job.makerspace_id,), role="write")
            if not owned.update(parts=[]):
                return False
            _finish(job, CardJob.State.SUCCEEDED, result=result)
        return False
    if job.parts:
        from .job_outputs import assemble
        result = assemble(job)
    if job.kind in ("bulk_sheet", "bulk_per_person", "zip", "photo_cleanup") and not result:
        _finish(job, CardJob.State.FAILED, error="nothing_rendered")
    elif result:
        _publish_output(job, result)
    else:
        _finish(job, CardJob.State.SUCCEEDED)
    return False


def _publish_output(job, result):
    from .job_outputs import discard_part, discard_parts

    published = False
    try:
        if job.params.get("receipts_on_success"):
            from .job_event_output import complete
            published = complete(job, result, _finish)
        else:
            published = _finish(job, CardJob.State.SUCCEEDED, result=result)
        if published:
            transaction.on_commit(lambda: discard_parts(job.pk), robust=True)
    finally:
        if not published:
            discard_part(result[0])
