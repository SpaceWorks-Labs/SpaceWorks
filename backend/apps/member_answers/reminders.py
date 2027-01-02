"""The scheduled "complete your details" reminders (decision 10), run inside the hourly membership sweep.

For every space with `membership.member_answers` on, one tenant at a time inside the skip-and-count source-gate boundary:
each active member whose details are incomplete gets at most `MAX_ROUNDS` reminders, `SPACING` apart, through the
notification catalogue (so preferences, channels and quiet hours apply). A member who completes their details has the
bookkeeping cleared, so a question added later starts a fresh cycle. Nobody is mailed while the switch is off.
"""
import logging
from datetime import timedelta

from django.db import transaction
from django.utils import timezone

from apps.member_answers import completeness
from apps.member_answers.models import MemberDetailsReminder
from apps.operations.cloud_jobs.contracts import BudgetExpired, GuardLost
from apps.makerspaces.constants import MEMBER_ANSWERS_FEATURE
from apps.operations.sweep_isolation import note_failure

logger = logging.getLogger(__name__)
MAX_ROUNDS = 3
SPACING = timedelta(days=7)
CHUNK = 1000


def _first_round(space, membership, now):
    return MemberDetailsReminder.objects.create(makerspace=space, membership=membership, sent_count=1, last_sent_at=now)


def claim_round(space, membership, now):
    """Commit the claimed round only when its notification is queued."""
    from apps.member_answers.notifications import notify_needed
    from apps.makerspaces.models import MakerspaceMembership

    with transaction.atomic():
        from apps.core.lock_order import lock_makerspaces
        lock_makerspaces((space.pk,), role="write", for_pii=True)
        if not MakerspaceMembership.objects.select_for_update(no_key=True).filter(
            pk=membership.pk, makerspace=space, status="active",
        ).exists():
            return None
        reminder = MemberDetailsReminder.objects.select_for_update().filter(membership=membership).first()
        if reminder is None:
            reminder = _first_round(space, membership, now)
        elif reminder.sent_count >= MAX_ROUNDS or (reminder.last_sent_at and now - reminder.last_sent_at < SPACING):
            return None
        else:
            reminder.sent_count += 1
            reminder.last_sent_at = now
            reminder.save(update_fields=["sent_count", "last_sent_at"])
        result = notify_needed(reminder)
        if result is None or not result.scheduled:
            transaction.set_rollback(True)
            return None
        return reminder


def _recipients(space):
    from apps.accounts import rbac
    from apps.makerspaces.models import MakerspaceMembership
    return rbac.scope_notification_policy(
        MakerspaceMembership.objects.select_related("user", "makerspace"), makerspace_id=space.pk,
    ).filter(status="active", receives_notifications=True, user__is_active=True, user__access_status="active",
             user__is_tenant_dump_stub=False).order_by("pk")


def remind_space(space, now):
    """Send the due reminders of one space; returns how many members were reminded."""
    sent, cursor = 0, 0
    recipients = _recipients(space)
    reminders = MemberDetailsReminder.objects.filter(makerspace=space)
    while rows := list(recipients.filter(pk__gt=cursor)[:CHUNK]):
        cursor = rows[-1].pk
        bad = completeness.incomplete_ids(space, rows)
        complete = [membership.pk for membership in rows if membership.pk not in bad]
        reminders.filter(membership_id__in=complete).delete()
        for membership in rows:
            if membership.pk in bad:
                try:
                    reminder = claim_round(space, membership, now)
                except (BudgetExpired, GuardLost):
                    raise
                except Exception as exc:
                    note_failure("member_answers.remind_space", exc)
                    logger.warning("member_details_reminder_failed", extra={
                        "membership_id": membership.pk, "error_class": type(exc).__name__,
                    })
                    continue
                if reminder is not None:
                    sent += 1
    # Members outside the reminder audience start a new cycle if they return to it.
    reminders.exclude(membership_id__in=recipients.values("pk")).delete()
    return sent


def send_details_reminders(*, now=None):
    from apps.makerspaces.scheduled_scope import live_space_ids
    from apps.makerspaces.servability import servable_queryset
    from apps.tenant_migration.gate_runtime import fanout_tenant_write
    now = now or timezone.now()
    counts = {"notified": 0, "skipped": 0, "failed": 0}
    for space in servable_queryset().filter(pk__in=live_space_ids(MEMBER_ANSWERS_FEATURE)).order_by("pk"):
        with fanout_tenant_write(space.pk, operation="member_details_reminders", counts=counts) as go:
            if not go:
                continue
            try:
                counts["notified"] += remind_space(space, now)
            except (BudgetExpired, GuardLost):
                raise  # the run lost its budget or guard: stop for operator reconciliation
            except Exception:
                counts["failed"] += 1
                logger.exception("member_details_reminders_failed", extra={"makerspace_id": space.pk})
    return counts
