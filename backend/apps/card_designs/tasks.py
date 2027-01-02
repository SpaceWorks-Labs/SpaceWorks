"""Celery tasks for card jobs, font fetches and result retention (#133, X-7).

Full server: each chunk dispatches the next. Free profile: `resume_card_jobs` runs on
the cloud tick and processes one chunk per job inside the bounded adapter, never by
recursion. Broker loss never loses a job: the resume sweep rediscovers it.
"""
import logging

from celery import shared_task

from apps.operations.cloud_jobs import bounded, rotation

logger = logging.getLogger(__name__)


def dispatch(job_id):
    try:
        process_card_job.delay(job_id)
    except Exception:
        logger.warning("card_job_dispatch_failed", extra={"job_id": job_id})


@shared_task
def process_card_job(job_id):
    from .job_runner import run_chunk
    more = run_chunk(job_id)
    if more:
        if bounded.active():
            bounded.defer()
        else:
            dispatch(job_id)
    return job_id


@shared_task
def resume_card_jobs(limit=25):
    from django.db.models import Q
    from django.utils import timezone
    from .cutouts import resume_stuck
    from .job_runner import run_chunk
    from .models import CardDesign, CardJob
    from .notifications import design_published
    from .staff_card_hooks import retry_staff_card_revocations
    from apps.makerspaces.servability import servable_q
    from apps.operations.sweep_isolation import keep_going
    from apps.tenant_migration.gate_runtime import fanout_tenant_write

    # First: on the free profile one job takes one row of the chunk, while designs that stay due can fill all of it.
    rows = CardJob.objects.filter(servable_q("makerspace"), state__in=("queued", "running")).filter(
        Q(lease_until__isnull=True) | Q(lease_until__lte=timezone.now()))
    for job_id in bounded.items(rotation.take(rows, "card-jobs", bounded.rows(limit, heavy=True))):
        with keep_going("card_job.resume", job_id=job_id):  # one that raises must not end the sweeps below
            if not bounded.active():
                dispatch(job_id)
            elif run_chunk(job_id):
                bounded.defer()
    resume_stuck(limit=bounded.rows(25))
    retry_staff_card_revocations(limit=limit)
    due_designs = CardDesign.objects.filter(
        servable_q("makerspace"), archived_at__isnull=True, event__isnull=False,
        event_reconcile_due_at__lte=timezone.now(),
    )
    counts = {"skipped": 0}
    # In turn, here and below: the rows of a frozen or read-only space stay due and must not fill every run.
    turn = rotation.batch(due_designs, "card-design-reconcile", bounded.rows(limit))
    for design_id, space_id in bounded.items(list(turn.values_list("pk", "makerspace_id"))):
        with (keep_going("card_design.event_reconcile", design_id=design_id),
              fanout_tenant_write(space_id, operation="card_design.event_reconcile", counts=counts) as allowed):
            if allowed:
                design_published(design_id)


@shared_task
def purge_expired_card_job_results(limit=200):
    """Bulk files are kept 7 days (Q-I1), then the object and its link go."""
    from django.db import transaction
    from django.db.models import Q
    from django.utils import timezone
    from rest_framework.exceptions import NotFound

    from apps.core.lock_order import lock_makerspace_rows
    from apps.operations.sweep_isolation import keep_going
    from apps.space_controls.write_policy import fanout_context
    from apps.tenant_migration.gate_errors import SourceMigrationGateClosed
    from apps.tenant_migration.gate_locks import held_for_storage
    from .job_outputs import discard_parts
    from .jobs import RESULT_TTL
    from .models import CardJob
    from .photo_batch import purge_expired_batches
    from .photo_batch_apply import expire_stalled
    from .storage import StorageUnavailable, delete
    expire_stalled(limit=bounded.rows(20))
    with keep_going("card_photo_batch_sweep"):
        purge_expired_batches(limit=bounded.rows(50))
    now = timezone.now()
    expired_result = Q(result_expires_at__lte=now) & ~Q(result_key="")
    rows = CardJob.objects.filter(expired_result | (Q(finished_at__lte=now - RESULT_TTL) & ~Q(parts=[])))
    # In turn: a file whose space is frozen, or that storage does not delete, stays due.
    for job in bounded.items(list(rotation.batch(rows, "card-job-results", bounded.rows(limit)))):
        try:
            if job.result_key and job.result_expires_at and job.result_expires_at <= now:
                candidate = CardJob.objects.filter(expired_result, pk=job.pk)
                # Storage runs with no row lock. A crash leaves the key on the expired row for the next sweep.
                # A paused space keeps the 7 days too.
                with fanout_context("card_photo_batch_expiry"), held_for_storage(job.makerspace_id):
                    with transaction.atomic():
                        # The people on these files are owed the deletion in an archived space too.
                        list(lock_makerspace_rows((job.makerspace_id,), role="write", no_key=True,
                                                  archived_cleanup=(job.makerspace_id,)))
                        locked = candidate.select_for_update(skip_locked=True).first()
                        key = locked.result_key if locked is not None else ""
                    if key:
                        try:
                            delete(key)
                        except StorageUnavailable:
                            logger.warning("card_job_result_delete_failed", extra={"job_id": job.pk})
                        else:
                            with transaction.atomic():
                                list(lock_makerspace_rows((job.makerspace_id,), role="write", no_key=True,
                                                          archived_cleanup=(job.makerspace_id,)))
                                candidate.filter(result_key=key).update(result_key="", result_size=0)
            if job.parts:
                with fanout_context("card_photo_batch_expiry"):
                    discard_parts(job.pk)
        except (NotFound, SourceMigrationGateClosed):
            continue


def dispatch_cutout(cutout_id):
    try:
        process_photo_cutout.delay(cutout_id)
    except Exception:
        logger.warning("photo_cutout_dispatch_failed", extra={"cutout_id": cutout_id})


# Decision 332(a): one attempt is at most a 5 s connect + 60 s read to the eraser (image_adapter.contract) plus
# decoding and a private upload. Retries stay bounded by the row's own MAX_ATTEMPTS (cutouts.py), not by Celery.
CUTOUT_SOFT_SECONDS, CUTOUT_HARD_SECONDS = 150, 180


@shared_task(bind=True, max_retries=None, soft_time_limit=CUTOUT_SOFT_SECONDS, time_limit=CUTOUT_HARD_SECONDS)
def process_photo_cutout(self, cutout_id):
    """One background-removal attempt (D314c); a transient provider failure re-queues itself with backoff."""
    from celery.exceptions import SoftTimeLimitExceeded
    from .cutouts import run, timed_out
    try:
        delay = run(cutout_id)
    except SoftTimeLimitExceeded:
        delay = timed_out(cutout_id)
    if delay:
        raise self.retry(countdown=delay)
    return cutout_id


@shared_task
def process_photo_batch(batch_id):
    """Apply a reviewed bulk photo batch, one bounded chunk at a time (D314c addendum)."""
    from .photo_batch_apply import apply_chunk
    if apply_chunk(batch_id):
        process_photo_batch.delay(batch_id)
    return batch_id


@shared_task
def fetch_card_font_task(family):
    from .font_fetch import fetch_family
    return fetch_family(family)


@shared_task
def refresh_wallet_passes(limit=100):
    """Live pass updates for renewals and expiries that happen outside a card service."""
    from .wallet.service import sweep_changed
    return sweep_changed(limit=bounded.rows(limit))


@shared_task
def remind_photo_requests(limit=200):
    """Q-I4: one reminder 7 days after a "photo needs update" request, then none."""
    from .photos import send_due_reminders
    return send_due_reminders(limit=bounded.rows(limit))
