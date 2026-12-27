"""Bounded stage recovery; canonical actions still enforce the clock on demand."""
import logging
from celery import shared_task
from django.db import transaction
from django.utils import timezone
from apps.events.models import Event, EventRegistration, HackathonApplication
from apps.events.contracts.providers import LockedContext
from apps.events.services_core import lock_event_parent
from apps.events.programme_locks import fences, lock_authority
from apps.makerspaces.guards import require_module_locked
from apps.makerspaces.servability import servable_q
from apps.events.tasks_sweeps import batch, take_ids
from apps.operations.cloud_jobs import bounded
from apps.tenant_migration.gate_runtime import boundary_tenant_write
from .work_models import StageReconcileCursor, StageActivationJob
from .definition_models import EventStageForm
from .response_models import StageFormAssignment
from .trigger_service import resolve_participant
from . import stage_workflow
from .activation_runs import pending_owner_ids
from apps.operations.sweep_isolation import note_failure

logger = logging.getLogger(__name__)


def reconcile_event(event_id, *, limit=100):
    seed = Event.objects.get(pk=event_id)
    from apps.makerspaces.guards import require_module
    require_module(seed.makerspace, "events")
    cursor = StageReconcileCursor.objects.filter(event=seed).first()
    after = cursor.last_owner_id if cursor else 0
    owners = set(EventRegistration.objects.filter(event=seed, member_id__gt=after).order_by("member_id").values_list("member_id", flat=True).distinct()[:limit])
    owners.update(HackathonApplication.objects.filter(event=seed, member_id__gt=after).order_by("member_id").values_list("member_id", flat=True).distinct()[:limit])
    owners.update(StageFormAssignment.objects.filter(event=seed, owner_member_id__gt=after).order_by("owner_member_id").values_list("owner_member_id", flat=True).distinct()[:limit])
    normal_owners = tuple(sorted(owners)[:limit])
    owners = set(normal_owners)
    jobs = list(StageActivationJob.objects.filter(event=seed, state="pending").order_by("pk")[:1])
    for job in jobs:
        owners.update(pending_owner_ids(job, limit))
    participant_owners = tuple(sorted(owners))
    owners.update(job.actor_id for job in jobs if job.actor_id)
    owners = tuple(sorted(owners))
    from .transactions import prepared_keys
    from apps.events.services_capabilities import admit_capabilities
    admit_capabilities(seed, "staged_forms.tasks.reconcile_event")
    with boundary_tenant_write(seed.makerspace_id), prepared_keys(seed.makerspace_id), transaction.atomic(), fences(
        tenant_ids=(seed.makerspace_id,), account_ids=owners,
    ):
        event = lock_event_parent(seed).get()
        event.makerspace = require_module_locked(event.makerspace_id, "events")
        cursor, _ = StageReconcileCursor.objects.get_or_create(event=event)
        cursor = StageReconcileCursor.objects.select_for_update().get(pk=cursor.pk)
        # Another worker advancing the page invalidates this predeclared owner set.
        if cursor.last_owner_id != after:
            return 0
        locks = LockedContext(event_id=event.pk, tenant_ids=(event.makerspace_id,), account_ids=owners)
        for job in jobs:
            if job.actor_id:
                lock_authority(job.actor, event)
        from .transactions import lock_stage_parents
        lock_stage_parents(event=event, owner_ids=participant_owners)
        definitions = list(EventStageForm.objects.select_for_update().filter(event=event, state="published").order_by("pk"))
        from .lifecycle import reschedule_event_locked
        for owner_id in participant_owners:
            try:
                with transaction.atomic():
                    subject = resolve_participant(event=event, owner_id=owner_id)
                    for definition in definitions:
                        stage_workflow.activate_locked(definition=definition, subject=subject, locks=locks)
                    reschedule_event_locked(event=event, locks=locks, owner_ids=(owner_id,))
                    stage_workflow.reconcile_deadlines_locked(
                        event=event, now=timezone.now(), locks=locks, owner_ids=(owner_id,))
            except Exception as exc:
                note_failure("events.reconcile_event", exc)
                logger.exception("stage_reconciliation_owner_failed",
                                 extra={"event_id": event_id, "owner_id": owner_id})
        for job in jobs:
            stage_workflow.process_activation_locked(job_id=job.pk, event=event, locks=locks, limit=limit)
        cursor.last_owner_id, cursor.version = (max(normal_owners) if normal_owners else 0), cursor.version + 1
        cursor.save()
        return len(owners)


@shared_task
def reconcile_stage_forms_task(limit=50):
    limit = batch(limit)
    from apps.makerspaces.scheduled_scope import live_space_ids
    from django.db.models import Exists, OuterRef
    events = Event.objects.filter(servable_q("makerspace"), makerspace_id__in=live_space_ids("events")).filter(
        Exists(EventStageForm.objects.filter(event_id=OuterRef("pk"))))
    limit = min(limit, 100)
    ids = (bounded.page(events.values_list("pk", flat=True)[:limit], "stage-form-events")
           if bounded.active() else take_ids("stage-form-events", events, limit=limit))
    processed = 0
    for event_id in ids:
        try:
            processed += reconcile_event(event_id)
        except Exception as exc:
            note_failure("events.reconcile_stage_forms_task", exc)
            logger.exception("stage_reconciliation_retry", extra={"event_id": event_id})
    return processed


@shared_task
def recover_stage_files_task(limit=50):
    from django.db.models import Q
    from .upload_models import StageFormAsset
    from .upload_jobs import validate_asset
    from apps.makerspaces.scheduled_scope import live_space_ids
    limit = batch(limit, heavy=True)
    now = timezone.now()
    rows = StageFormAsset.objects.filter(state__in=("uploaded", "validating"), expires_at__gt=now).filter(
        Q(lease_until__isnull=True) | Q(lease_until__lte=now)).filter(servable_q("event__makerspace"),
        event__makerspace_id__in=live_space_ids("events"))
    limit = min(limit, 100)
    ids = (bounded.page(rows.values_list("pk", flat=True)[:limit], "stage-file-validation")
           if bounded.active() else take_ids("stage-file-validation", rows, limit=limit))
    count = 0
    for pk in ids:
        try:
            validate_asset(pk)
            count += 1
        except Exception as exc:
            note_failure("events.recover_stage_files_task", exc)
            logger.exception("stage_file_validation_retry", extra={"asset_id": pk})
    return count


@shared_task
def sweep_stage_file_retention_task(limit=100):
    from .retention import sweep
    return sweep(limit=batch(limit, heavy=True))
