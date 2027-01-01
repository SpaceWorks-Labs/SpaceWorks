"""The claim and the handover are one transaction (decision 2398).

The step row and the durable outbox row are written together: a crash leaves both or neither, and what happens to
the mail afterwards is the outbox's retry. A failure before the handover keeps the step due and is retried at a
growing distance, a limited number of times, under an operations incident that closes with the reason. A source that keeps its own outbox and cannot run inside the claim
(``hands_over_in_claim=False``) claims first; its claim is a lease that a later pass takes over, and the outbox's
own key keeps a second handover from mailing again.
"""
from dataclasses import asdict
from datetime import timedelta
from uuid import uuid4

from django.db.models import CharField, DateTimeField, Exists, ExpressionWrapper, F, OuterRef, Q, Value
from django.db.models.functions import Cast

from apps.core.lock_order import lock_makerspaces
from apps.notifications.emit import emit_notification
from apps.operations.models_reminders import ReminderSchedule
from apps.operations.reminder_services import _reminder_write, _reminders, complete_reminder

RETRY = timedelta(minutes=15)  # doubled after each failure
MAX_ATTEMPTS = 9  # the last one about three days after the first; time a space spends paused does not count
LEASE = timedelta(hours=1)


class NotHandedOver(Exception):
    """The sender did not take the message."""


class SourceOff(Exception):
    """The source was switched off while the step was being built."""


def due_ids(makerspace, source, now, limit):
    return list(_reminders(makerspace).filter(
        source=source.key, state=ReminderSchedule.State.PENDING, remind_at__lte=now,
    ).order_by("remind_at", "pk").values_list("pk", flat=True)[:limit])


def _locked(makerspace, row_id, now):
    return _reminders(makerspace).select_for_update(skip_locked=True).filter(
        pk=row_id, state=ReminderSchedule.State.PENDING, remind_at__lte=now).first()


def _claim(row, now):
    row.state, row.claim_token, row.claimed_at = ReminderSchedule.State.CLAIMED, uuid4(), now
    row.save(update_fields=["state", "claim_token", "claimed_at"])


def _incident(makerspace, source, row):
    from apps.integrations.operation_failure_policy import safely
    safely(space=makerspace, integration=f"reminder:{source.key}", kind="delivery", source=row)


def close_if_settled(makerspace, source, now, *, closed):
    """Close the source's open incident once none of its due steps is left, whatever their counters say."""
    from apps.integrations.operation_failure_policy import is_open, safely
    integration = f"reminder:{source.key}"
    if not is_open(makerspace, integration, "delivery"):
        return
    planned = ExpressionWrapper(F("due_at") + F("offset_seconds") * Value(timedelta(seconds=1)),
                                output_field=DateTimeField())
    if _reminders(makerspace).alias(planned=planned).filter(
            source=source.key, planned__lte=now,
            state__in=(ReminderSchedule.State.PENDING, ReminderSchedule.State.CLAIMED)).exists():
        return
    safely(space=makerspace, integration=integration, kind="delivery", recovered=True, closed_reason=closed)


def deliver(makerspace, source, row, now, local_tz, *, current, enabled):
    """Build and hand over one claimed step: "dispatched", "skipped" or "failed"."""
    message = source.build(makerspace, row, now, local_tz)
    if message is None:
        return "skipped"
    tenant = current(makerspace)
    if not enabled(tenant, source):
        raise SourceOff
    if source.dispatch is None:
        emit_notification(tenant, **asdict(message))  # the staff emitter has no delivery receipt
        return "dispatched"
    result = source.dispatch(tenant, row, message, now, local_tz)
    if result and result.failed_counts:
        if not source.failure_is_final:
            raise NotHandedOver
        return "failed"
    return "dispatched" if result is None or result.delivered_counts or result.scheduled else "skipped"


def hand_over(makerspace, source, row_id, now, local_tz, *, current, enabled):
    """Claim, build and hand over one step in one transaction. None when another worker has it."""
    with _reminder_write(makerspace.pk):
        # Full strength from the start: a dispatch that mails an owner serialises on the space, and the
        # key share taken here cannot be upgraded afterwards.
        lock_makerspaces((makerspace.pk,), role="write", serialize=True, for_pii=True)
        row = _locked(makerspace, row_id, now)
        if row is not None and source.normalize_claim is not None:
            row = _locked(makerspace, source.normalize_claim(makerspace, row).pk, now)
        if row is None:
            return None
        _claim(row, now)
        outcome = deliver(makerspace, source, row, now, local_tz, current=current, enabled=enabled)
        complete_reminder(makerspace=makerspace, reminder_id=row.pk, claim_token=row.claim_token,
                          now=now, failed=outcome == "failed")
        return outcome


def keep_due(makerspace, source, row_id, now, *, claim_token=None):
    """After a failure: try again after a growing delay, give up after MAX_ATTEMPTS, and tell staff either way."""
    with _reminder_write(makerspace.pk):
        lock_makerspaces((makerspace.pk,), role="write", for_pii=True)
        if claim_token is not None:  # a committed claim of a source with its own outbox
            _reminders(makerspace).filter(
                pk=row_id, claim_token=claim_token, state=ReminderSchedule.State.CLAIMED,
            ).update(state=ReminderSchedule.State.PENDING, claim_token=None, claimed_at=None)
        row = _reminders(makerspace).select_for_update().filter(
            pk=row_id, state=ReminderSchedule.State.PENDING).first()
        if row is None:
            return
        row.attempts += 1
        row.remind_at = now + RETRY * 2 ** (row.attempts - 1)
        row.save(update_fields=["attempts", "remind_at"])
        _incident(makerspace, source, row)
        if row.attempts >= MAX_ATTEMPTS:
            _claim(row, now)
            complete_reminder(makerspace=makerspace, reminder_id=row.pk, claim_token=row.claim_token,
                              now=now, failed=True)
            close_if_settled(makerspace, source, now, closed="gave_up")


def take_over(makerspace, source, now):
    """A claim whose worker is gone is due again once its lease is over."""
    with _reminder_write(makerspace.pk):
        _reminders(makerspace).filter(
            source=source.key, state=ReminderSchedule.State.CLAIMED, claimed_at__lte=now - LEASE,
        ).update(state=ReminderSchedule.State.PENDING, claim_token=None, claimed_at=None)


def _completed_lately(makerspace, source_key, now):
    # A rolling day, not the calendar day: a mail held over the quiet hours arrives after midnight.
    return _reminders(makerspace).filter(
        source=source_key, state=ReminderSchedule.State.COMPLETED, completed_at__gt=now - timedelta(hours=24))


def handed_lately(makerspace, source_key, item_pk, now):
    """Whether the preferred source handed over a step for this item in the last day (one mail per item)."""
    return _completed_lately(makerspace, source_key, now).filter(
        Q(subject=str(item_pk)) | Q(subject__startswith=f"{item_pk}:")).exists()


def without_handed_lately(queryset, makerspace, source_key, now):
    """The same rule inside a discovery query, for a source whose subject is the row's key."""
    done = _completed_lately(makerspace, source_key, now).filter(subject=Cast(OuterRef("pk"), CharField()))
    return queryset.filter(~Exists(done))
