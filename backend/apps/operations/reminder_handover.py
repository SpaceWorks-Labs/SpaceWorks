"""The claim and the handover are one transaction (decision 2398).

The step row and the durable outbox row are written together: a crash leaves both or neither, and what happens to
the mail afterwards is the outbox's retry. A failure before the handover keeps the step due, for a limited time,
and raises an operations incident for staff. A source that keeps its own outbox and cannot run inside the claim
(``hands_over_in_claim=False``) claims first; its claim is a lease that a later pass takes over, and the outbox's
own key keeps a second handover from mailing again.
"""
from dataclasses import asdict
from datetime import timedelta
from uuid import uuid4

from django.db.models import CharField, Exists, OuterRef, Q
from django.db.models.functions import Cast

from apps.core.lock_order import lock_makerspaces
from apps.makerspaces.local_time import local_day_bounds, to_local
from apps.notifications.emit import emit_notification
from apps.operations.models_reminders import ReminderSchedule
from apps.operations.reminder_services import _reminder_write, _reminders, complete_reminder

RETRY = timedelta(minutes=15)
GIVE_UP = timedelta(days=3)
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


def _planned(row):
    return row.due_at + timedelta(seconds=row.offset_seconds)


def _incident(makerspace, source, row, *, recovered=False):
    from apps.integrations.operation_failure_policy import safely
    safely(space=makerspace, integration=f"reminder:{source.key}", kind="delivery", source=row, recovered=recovered)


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
        lock_makerspaces((makerspace.pk,), role="write", for_pii=True)
        row = _locked(makerspace, row_id, now)
        if row is not None and source.normalize_claim is not None:
            row = _locked(makerspace, source.normalize_claim(makerspace, row).pk, now)
        if row is None:
            return None
        retried = row.remind_at > _planned(row)
        _claim(row, now)
        outcome = deliver(makerspace, source, row, now, local_tz, current=current, enabled=enabled)
        complete_reminder(makerspace=makerspace, reminder_id=row.pk, claim_token=row.claim_token,
                          now=now, failed=outcome == "failed")
        if retried and outcome == "dispatched":
            _incident(makerspace, source, row, recovered=True)
        return outcome


def keep_due(makerspace, source, row_id, now, *, claim_token=None):
    """After a failure: try again later, give up after GIVE_UP, and tell staff either way."""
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
        if now - max(_planned(row), row.created_at) >= GIVE_UP:
            _claim(row, now)
            complete_reminder(makerspace=makerspace, reminder_id=row.pk, claim_token=row.claim_token,
                              now=now, failed=True)
        else:
            row.remind_at = now + RETRY
            row.save(update_fields=["remind_at"])
        _incident(makerspace, source, row)


def take_over(makerspace, source, now):
    """A claim whose worker is gone is due again once its lease is over."""
    with _reminder_write(makerspace.pk):
        _reminders(makerspace).filter(
            source=source.key, state=ReminderSchedule.State.CLAIMED, claimed_at__lte=now - LEASE,
        ).update(state=ReminderSchedule.State.PENDING, claim_token=None, claimed_at=None)


def _completed_today(makerspace, source_key, now):
    start = local_day_bounds(makerspace, to_local(makerspace, now).date())[0]
    return _reminders(makerspace).filter(
        source=source_key, state=ReminderSchedule.State.COMPLETED, completed_at__gte=start)


def handed_today(makerspace, source_key, item_pk, now):
    """Whether the preferred source already handed over a step for this item today (one mail per item and pass)."""
    return _completed_today(makerspace, source_key, now).filter(
        Q(subject=str(item_pk)) | Q(subject__startswith=f"{item_pk}:")).exists()


def without_handed_today(queryset, makerspace, source_key, now):
    """The same rule inside a discovery query, for a source whose subject is the row's key."""
    done = _completed_today(makerspace, source_key, now).filter(subject=Cast(OuterRef("pk"), CharField()))
    return queryset.filter(~Exists(done))
