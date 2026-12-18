"""Decision 980: resume every pause whose resume day has come, inside the hourly membership sweep.

One tenant at a time inside the skip-and-count source-gate boundary, like the guest-pass sweeps. A failure for one
pause is logged and counted, never raised, so it cannot hide the renewals that run beside it.
"""
import logging

from django.utils import timezone

logger = logging.getLogger(__name__)


def run_freeze_resumes(*, now=None):
    from apps.makerspaces.membership_freeze import FEATURE
    from apps.makerspaces.membership_freeze_services import due_freezes, end_freeze
    from apps.makerspaces.scheduled_scope import live_space_ids
    from apps.makerspaces.servability import servable_queryset
    from apps.tenant_migration.gate_runtime import fanout_tenant_write

    now = now or timezone.now()
    counts = {"resumed": 0, "skipped": 0, "failed": 0}
    # Documented behaviour (REVIEW-984 #8, decision 980): a space that switched `membership.freeze` off is not swept,
    # because the feature is inert there. Pauses resume on the first sweep after it is switched back on, and the term
    # then moves by the whole interval since the pause began.
    for space in servable_queryset().filter(pk__in=live_space_ids(FEATURE)).order_by("pk"):
        with fanout_tenant_write(space.pk, operation="membership_freeze_resume", counts=counts) as go:
            if not go:
                continue
            for freeze_id in list(due_freezes(space.pk, now).values_list("pk", flat=True)[:200]):
                try:
                    end_freeze(None, space.pk, freeze_id, automatic=True)
                    counts["resumed"] += 1
                except Exception:
                    counts["failed"] += 1
                    logger.exception("membership_freeze_resume_failed", extra={"freeze_id": freeze_id})
    return counts
