"""Queued catch-up activation: bounded retries, and a record of everyone it skipped."""
import logging
import re

from django.db import transaction
from django.utils import timezone

from apps.events import event_authority
from apps.payments.event_payouts.errors import require

from .response_models import StageFormAssignment

logger = logging.getLogger(__name__)

MAX_ATTEMPTS = 3


def pending_owner_ids(job, limit):
    """The next page: everyone not yet tried, then the failed people still owed a retry."""
    page = job.participant_ids[job.cursor:job.cursor + limit]
    if page:
        return page
    return [row["participant_id"] for row in job.failures if row["retry"]][:limit]


def _reason(exc):
    detail = getattr(exc, "detail", None)
    code = detail.get("code") if isinstance(detail, dict) else getattr(exc, "code", None)
    # Codes only: an exception message can carry personal values.
    return str(code) if re.fullmatch(r"[a-z_]{1,64}", str(code or "")) else "activation_failed"


def process_activation_locked(*, job_id, event, locks, limit):
    from apps.audit.services import record

    from . import stage_workflow
    from .transactions import require_outer
    from .trigger_service import catchup_subject
    from .work_models import StageActivationJob
    require_outer(locks, event)
    job = StageActivationJob.objects.select_for_update().select_related("stage_form").get(pk=job_id, event=event)
    if job.state != "pending":
        return
    # A queued command never preserves revoked authoring authority or stale forms.
    if (job.actor is None or not event_authority.can(job.actor, event, "edit_details")
            or job.effective_due_at <= timezone.now() or job.stage_form.state != "published"
            or job.pinned_form_revision_id != job.stage_form.current_revision_id):
        job.state, job.version = "cancelled", job.version + 1
        job.save()
        record(None, "event.stage_form.activation_cancelled", makerspace=event.makerspace, target=job,
               meta={"job_id": job.pk, "new_state": job.state})
        return
    first_pass = job.cursor < len(job.participant_ids)
    selected = pending_owner_ids(job, limit)
    require(set(selected) <= set(locks.account_ids), "owner_fence_required")
    tried = {row["participant_id"]: row["attempts"] for row in job.failures if row["participant_id"] in selected}
    failures = [row for row in job.failures if row["participant_id"] not in selected]
    for owner_id in selected:
        attempts = tried.get(owner_id, 0) + 1
        try:
            # One savepoint per person: a failure leaves nothing behind, so a retry never sends twice.
            with transaction.atomic():
                subject = catchup_subject(job.stage_form, event=event, owner_id=owner_id)
                if subject is None:
                    failures.append({"participant_id": owner_id, "reason": "not_eligible",
                                     "attempts": attempts, "retry": False})
                    continue
                assignment = stage_workflow.activate_locked(
                    definition=job.stage_form, subject=subject, locks=locks, due_at=job.effective_due_at)
                if assignment and assignment.imported_paused:
                    from .assignment_workflow import reactivate_imported_locked
                    assignment = StageFormAssignment.objects.select_for_update().get(pk=assignment.pk)
                    reactivate_imported_locked(assignment, due_at=job.effective_due_at, actor=job.actor)
        except Exception as exc:
            logger.exception("stage_activation_owner_failed", extra={"job_id": job_id, "owner_id": owner_id})
            failures.append({"participant_id": owner_id, "reason": _reason(exc),
                             "attempts": attempts, "retry": attempts < MAX_ATTEMPTS})
    if first_pass:
        job.cursor += len(selected)
    job.failures, job.version = failures, job.version + 1
    if job.cursor >= len(job.participant_ids) and not any(row["retry"] for row in failures):
        job.state = "partial" if failures else "completed"
    job.save()
    record(None, "event.stage_form.activation_progress", makerspace=event.makerspace, target=job,
           meta={"job_id": job.pk, "cursor": job.cursor, "new_state": job.state, "skipped_count": len(failures),
                 "skipped_reasons": sorted({row["reason"] for row in failures})})


def recent_runs(definition, *, limit=5):
    """What staff see: the latest runs of this stage form, with who was skipped and why."""
    return [{"id": job.pk, "state": job.state, "due_at": job.effective_due_at, "created_at": job.created_at,
             "participant_count": len(job.participant_ids), "processed_count": job.cursor,
             "skipped": [{"participant_id": row["participant_id"], "reason": row["reason"],
                          "retrying": row["retry"] and job.state == "pending"} for row in job.failures]}
            for job in definition.activation_jobs.order_by("-pk")[:limit]]
