"""Decision 980 / REVIEW-984: announce a pinned notice that was scheduled and has now gone live.

`notices._announce_if_due` only runs at post/edit time, so a pinned notice posted with a FUTURE `starts_at` was never
announced when it went live. This sweep, riding the hourly membership sweep, finds live, pinned, never-announced notices
and announces each exactly once: `announced_at` is stamped by the announcement itself and the row is locked while it
is sent, so a repeat sweep, a concurrent edit or a post-time announcement cannot send it twice.
"""
import logging

from django.db import transaction
from django.utils import timezone

from apps.core.lock_order import enter_pii_fence, lock_makerspace

logger = logging.getLogger(__name__)


def run_notice_announcements(*, now=None):
    from apps.makerspaces.servability import servable_queryset
    from apps.notifications import notices
    from apps.notifications.models_notices import SpaceNotice
    from apps.tenant_migration.gate_runtime import fanout_tenant_write

    now = now or timezone.now()
    counts = {"announced": 0, "skipped": 0, "failed": 0}
    due = SpaceNotice.objects.filter(pinned=True, announced_at__isnull=True, removed_at__isnull=True,
                                     starts_at__lte=now).values("makerspace_id")
    for space in servable_queryset().filter(pk__in=due).order_by("pk"):
        if not notices.board_on(space):
            continue
        with fanout_tenant_write(space.pk, operation="notice_announce_sweep", counts=counts) as go:
            if not go:
                continue
            ids = list(notices.live_q_rows(space, now).filter(pinned=True, announced_at__isnull=True)
                       .values_list("pk", flat=True)[:100])
            for notice_id in ids:
                try:
                    with transaction.atomic():
                        enter_pii_fence((space.pk,))
                        live_space = lock_makerspace(space.pk, role="write", no_key=True)
                        if not notices.board_on(live_space):
                            break
                        notice = SpaceNotice.objects.select_for_update().get(pk=notice_id, makerspace=live_space)
                        actor = notice.updated_by or notice.created_by
                        if notice.announced_at is None:
                            notices._announce_if_due(actor, live_space, notice, now)
                            announced = notice.announced_at is not None
                        else:
                            announced = False
                    counts["announced"] += int(announced)
                except Exception:
                    counts["failed"] += 1
                    logger.exception("notice_announce_sweep_failed", extra={"notice_id": notice_id})
    return counts
