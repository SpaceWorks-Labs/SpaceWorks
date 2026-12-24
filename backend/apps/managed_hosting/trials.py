"""Trials (#187A): reminders before the end (7 and 1 days), read-only when it ends.

Read-only reuses #185's mode with ``source=trial_expired``; assigning a plan again lifts
only that source. Reminders are platform mail to the space's Space Managers.
"""

import logging

from django.utils.translation import gettext, gettext_noop, ngettext
import math
from datetime import timedelta

from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from apps.core.lock_order import lock_makerspace
from apps.audit import services as audit
from apps.space_controls.errors import SpaceControlConflict
from apps.space_controls.notifications import schedule_manager_mail
from apps.operations.cloud_jobs import rotation

from .models import SpacePlanAssignment

logger = logging.getLogger(__name__)

REMINDER_DAYS = (7, 1)
EXPIRED_REASON = gettext_noop("The trial of this space has ended. Ask the platform operator to choose a plan.")


def remind(row, now):
    # Two overlapping sweeps must not both pass the "not yet reminded" check and mail twice: the marker is
    # re-read and written under the row lock, and the mail goes out on commit (never for a rolled-back marker).
    with transaction.atomic():
        locked = SpacePlanAssignment.objects.select_for_update().select_related("plan").get(pk=row.pk)
        # The sweep's copy of the row can be stale: a plan re-assigned since then restarted the trial, so the
        # end date and the "already reminded" markers are judged on the locked row only.
        if locked.trial_ends_at is None or locked.trial_ends_at <= now or locked.trial_expired_at is not None:
            return False
        days_left = math.ceil((locked.trial_ends_at - now).total_seconds() / 86400)
        keys = [f"trial:{days}" for days in REMINDER_DAYS
                if days_left <= days and f"trial:{days}" not in locked.reminders_sent]
        if not keys:
            return False
        space = row.makerspace
        from apps.makerspaces.local_time import to_local
        name, plan, ends = space.name, locked.plan.name, f"{to_local(space, locked.trial_ends_at):%Y-%m-%d}"
        schedule_manager_mail(space.pk,
                              subject=lambda: ngettext("%(name)s: your trial ends in %(days)s day",
                                                       "%(name)s: your trial ends in %(days)s days", days_left)
                              % {"name": name, "days": days_left},
                              body=lambda: gettext(
                                  "The %(plan)s trial for %(name)s ends on %(date)s. After that the space becomes "
                                  "read-only until a plan is chosen. Contact the platform operator to continue."
                              ) % {"plan": plan, "name": name, "date": ends},
                              event="managed_hosting_trial_reminder")
        locked.reminders_sent = [*locked.reminders_sent, *keys]
        locked.save(update_fields=["reminders_sent"])
        return True


def expire(row, now):
    from apps.space_controls.models import SpaceControlState
    from apps.space_controls.services_access import set_read_only

    with transaction.atomic():
        lock_makerspace(row.makerspace_id, role="lock_only")
        locked = SpacePlanAssignment.objects.select_for_update().get(pk=row.pk)
        # A plan assigned after the sweep read its copy restarted the trial (a new end date): that trial is not over.
        if (locked.trial_expired_at is not None or locked.trial_ends_at != row.trial_ends_at
                or locked.trial_ends_at is None or locked.trial_ends_at > now):
            return False
        locked.trial_expired_at = now
        locked.save(update_fields=["trial_expired_at"])
        audit.record(None, "managed_hosting.trial_expired", makerspace=locked.makerspace, target=locked.makerspace,
                     meta={"plan_id": locked.plan_id})
        set_read_only(None, row.makerspace_id, gettext(EXPIRED_REASON), source=SpaceControlState.ReadOnlySource.TRIAL_EXPIRED)
    return True


def sweep(now=None):
    now = now or timezone.now()
    counts = {"reminded": 0, "expired": 0}
    from .hosting_type import hosted_q, hosting_active
    if not hosting_active():
        return counts  # decision 236: with hosting off every space is own
    # Filter in the query (not after the slice), so own spaces never starve hosted ones (227c).
    from apps.makerspaces.models import Makerspace
    due = Q(trial_ends_at__lte=now)
    for days in REMINDER_DAYS:
        due |= Q(trial_ends_at__lte=now + timedelta(days=days)) & ~Q(reminders_sent__contains=[f"trial:{days}"])
    rows = SpacePlanAssignment.objects.select_related("makerspace", "plan").filter(
        hosted_q(), due, trial_expired_at__isnull=True,
        makerspace__lifecycle_state__in=[Makerspace.LifecycleState.ACTIVE, Makerspace.LifecycleState.SUSPENDED],
    )
    # In turn, each row on its own: one that is refused or fails stays due and must not hold back the others.
    for row in rotation.batch(rows, "hosting-trial", 200):
        try:
            if row.trial_ends_at <= now:
                counts["expired"] += int(expire(row, now))
            else:
                counts["reminded"] += int(remind(row, now))
        except SpaceControlConflict:
            continue
        except Exception:
            counts["failed"] = counts.get("failed", 0) + 1
            logger.exception("managed_hosting_trial_failed", extra={"assignment_id": row.pk})
    return counts
