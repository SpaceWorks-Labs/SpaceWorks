"""Decision 980 / REVIEW-984: announce a pinned notice that was scheduled and has now gone live.

`notices._announce_if_due` only runs at post/edit time, so a pinned notice posted with a FUTURE `starts_at` was never
announced when it went live. This sweep, riding the hourly membership sweep, finds live, pinned, never-announced notices
and announces each exactly once: `announced_at` is stamped by the announcement itself and the row is locked while it
is sent, so a repeat sweep, a concurrent edit or a post-time announcement cannot send it twice.
The poster's live authority sends it. When the poster is gone (no creator) or no longer manages members, the space
itself announces it to all its members (decision 2075, line-messages-02-r3): no person is the sender, and the
`notice.announced` audit row has no actor. The module and `membership.broadcasts` switches, the row lock and the
once-only `announced_at` stamp apply either way. `counts["skipped"]` stays in the result for its callers; nothing
is skipped for want of a sender any more.
"""
import logging

from django.db import transaction
from django.utils import timezone

from apps.core.lock_order import enter_pii_fence, lock_makerspace

logger = logging.getLogger(__name__)


def _may_announce(actor, space):
    from apps.accounts import rbac
    return actor is not None and actor.is_active and rbac.can(actor, rbac.Action.MANAGE_MEMBERS, space.pk)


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
                        announced = False
                        if notice.announced_at is None:
                            as_space = not _may_announce(actor, live_space)
                            notices._announce_if_due(None if as_space else actor, live_space, notice, now,
                                                     system=as_space)
                            announced = notice.announced_at is not None
                    counts["announced"] += int(announced)
                except Exception:
                    counts["failed"] += 1
                    logger.exception("notice_announce_sweep_failed", extra={"notice_id": notice_id})
    return counts
