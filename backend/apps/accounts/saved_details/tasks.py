"""G schedules these bounded recoverable workers; HTTP never waits for storage."""
from datetime import timedelta
import logging

from celery import shared_task
from django.db.models import F, Q
from django.utils import timezone

from apps.operations.cloud_jobs import bounded

from .access import eligible_owners
from .assets import validate_resume
from .exports import build_export
from .intents import apply_intent
from .lifecycle import expire_exports, expire_intents_and_receipts, run_object_cleanup
from .models import AccountSavedDetailsExportJob, MemberSavedAsset, SavedDetailUpdateIntent, SavedDetailsObjectCleanup
from .resume_retirement import retire_unreferenced_resumes

logger = logging.getLogger(__name__)


@shared_task
def process_saved_details():
    expire_exports()
    expire_intents_and_receipts()
    now = timezone.now()
    stale_claim = now - timedelta(minutes=15)
    # Only eligible owners are selected: a worker refuses the others before writing anything,
    # so their rows would otherwise head every batch for ever.
    owners = eligible_owners().values("pk")
    groups = (
        (SavedDetailUpdateIntent.objects.filter(state="pending", user__in=owners).order_by("pk")
         .values_list("pk", flat=True)[:bounded.rows(100)], apply_intent),
        (MemberSavedAsset.objects.filter(state="validating", user__in=owners)
         .filter(Q(claim_uuid__isnull=True) | Q(updated_at__lte=stale_claim))
         .order_by("updated_at", "pk").values_list("pk", flat=True)[:bounded.rows(25, heavy=True)], validate_resume),
        (AccountSavedDetailsExportJob.objects.filter(Q(state="queued") | Q(state="building", started_at__lt=stale_claim),
                                                     user__in=owners)
         .order_by("created_at", "pk").values_list("pk", flat=True)[:bounded.rows(10, heavy=True)], build_export),
        (MemberSavedAsset.objects.filter(next_cleanup_at__lte=now, user__in=owners).exclude(state__in=["deleting", "deleted"])
         .order_by("user_id").values_list("user_id", flat=True).distinct()[:bounded.rows(100, heavy=True)], retire_unreferenced_resumes),
        # A first deletion (never completed) goes ahead of the repeats, which only ever grow.
        (SavedDetailsObjectCleanup.objects.filter(next_attempt_at__lte=now)
         .order_by(F("completed_at").asc(nulls_first=True), "next_attempt_at", "pk")
         .values_list("pk", flat=True)[:bounded.rows(100, heavy=True)], run_object_cleanup),
    )
    for ids, run in groups:
        for pk in bounded.items(list(ids)):
            try:
                run(pk)
            except Exception:
                logger.warning("Saved details work requires retry", extra={"work_kind": run.__name__})
                _push_back(run, pk)


def _push_back(run, pk):
    """Move a failing row behind the others so it cannot starve a one-row batch."""
    if run is validate_resume:
        MemberSavedAsset.objects.filter(pk=pk, state="validating").update(updated_at=timezone.now())
    elif run is retire_unreferenced_resumes:
        MemberSavedAsset.objects.filter(user_id=pk, next_cleanup_at__lte=timezone.now()).update(
            next_cleanup_at=timezone.now() + timedelta(hours=6))
