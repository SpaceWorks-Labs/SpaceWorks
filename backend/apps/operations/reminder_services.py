"""Idempotent schedule/claim/complete primitives.

A notification may have escaped before a worker died, so no claim is ever repeated blindly. The sweeper commits a
claim together with its handover (``reminder_handover``); only a source whose own outbox key stops a second mail
claims first and has that claim taken over when its lease ends.
"""

from django.utils.translation import gettext
from datetime import datetime, timedelta, timezone as datetime_timezone
from contextlib import contextmanager
from uuid import uuid4

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from apps.accounts import rbac
from apps.core.lock_order import lock_makerspace
from apps.makerspaces.models import Makerspace
from apps.operations.models_reminders import ReminderSchedule
from apps.tenant_migration.gate_runtime import _boundary_shared_locks, tenant_write


@contextmanager
def _reminder_write(makerspace_id):
    """Reuse a validated dispatch boundary, or acquire the standalone write gate.

    The sweeper holds a shared advisory lock on a dedicated connection. Acquiring
    it again on the application connection can block behind a waiting migration
    writer which itself waits for the first lock. The gate's ContextVar identifies
    exactly which boundaries this execution context already holds, so no caller
    flag or fabricated actor can bypass the standalone gate.
    """
    if makerspace_id is None or not rbac.scope_for_scheduled_work(
        Makerspace.objects.all(), makerspace_id=makerspace_id, field="pk",
    ).exists():
        raise ValidationError(gettext("Reminder makerspace is unavailable for scheduled work."))
    if makerspace_id in _boundary_shared_locks.get():
        with transaction.atomic():
            yield
    else:
        with tenant_write(makerspace_id):
            yield


def _reminders(makerspace):
    return rbac.scope_for_scheduled_work(
        ReminderSchedule.objects.all(), makerspace_id=makerspace.pk,
    )


def utc_time(value):
    if not isinstance(value, datetime) or timezone.is_naive(value):
        raise ValidationError(gettext("Reminder timestamps must be timezone-aware."))
    try:
        return value.astimezone(datetime_timezone.utc)
    except (OverflowError, ValueError) as exc:
        raise ValidationError(gettext("Reminder UTC timestamp is out of range.")) from exc


def _identifier(value, name, maximum):
    if not isinstance(value, str) or not value.strip() or len(value) > maximum:
        raise ValidationError(gettext('{name} must contain 1 to {maximum} characters.').format(name=name, maximum=maximum))
    return value


def schedule_reminders(*, makerspace, source, subject, kind, due_at, offsets=(0,)):
    """One identity per tenant/source/subject/kind/offset, even if due time moves.

    Only pending rows move with a changed due date. Completed or uncertain claims
    remain tombstones. For recurring subjects include the occurrence in subject.
    No subject content, email address or User FK is stored here.
    """
    source = _identifier(source, "Source", 80)
    subject = _identifier(subject, "Subject", 160)
    kind = _identifier(kind, "Kind", 80)
    due_at = utc_time(due_at)
    if not isinstance(offsets, (list, tuple)) or len(offsets) > 100:
        raise ValidationError(gettext("Offsets must be a list or tuple with at most 100 steps."))
    if any(type(offset) is not int or not -(2**31) <= offset < 2**31 for offset in offsets):
        raise ValidationError(gettext("Offsets must be signed 32-bit integral seconds."))
    try:
        times = {offset: due_at + timedelta(seconds=offset) for offset in offsets}
    except OverflowError as exc:
        raise ValidationError(gettext("Reminder time is out of range.")) from exc
    with _reminder_write(makerspace.pk):
        rows = []
        for offset, remind_at in times.items():
            row, _ = _reminders(makerspace).get_or_create(
                makerspace=makerspace, source=source, subject=subject, kind=kind,
                offset_seconds=offset, defaults={"due_at": due_at, "remind_at": remind_at},
            )
            # Only a moved due time re-times a step: a retry or a wait keeps its own moment.
            _reminders(makerspace).filter(
                pk=row.pk, makerspace=makerspace, state=ReminderSchedule.State.PENDING,
            ).exclude(due_at=due_at).update(due_at=due_at, remind_at=remind_at, attempts=0)
            row = _reminders(makerspace).get(pk=row.pk)
            rows.append(row)
        return tuple(rows)


def claim_reminders(*, makerspace, source, now=None, limit=200, normalize_claim=None):
    """Commit disjoint claims with skip_locked, before calling the emit path.

    Call from autocommit: an outer transaction could roll back the claim after an
    external send. The gate's separate lock-only connection is safe to hold here.
    Optional domain normalization runs under the candidate locks in this same
    transaction, so a legacy identity cannot become an unrecoverable claim first.
    """
    if transaction.get_connection().in_atomic_block or not transaction.get_autocommit():
        raise RuntimeError("Reminder dispatch claims require autocommit.")
    source = _identifier(source, "Source", 80)
    now = utc_time(timezone.now() if now is None else now)
    if type(limit) is not int or limit < 1:
        raise ValidationError(gettext("Claim limit must be a positive integer."))
    with _reminder_write(makerspace.pk):
        lock_makerspace(makerspace.pk, role="write", no_key=True)  # the space before its reminder rows
        rows = list(
            _reminders(makerspace).select_for_update(skip_locked=True)
            .filter(makerspace=makerspace, source=source,
                    state=ReminderSchedule.State.PENDING, remind_at__lte=now)
            .order_by("remind_at", "pk")[:limit]
        )
        if normalize_claim is not None:
            canonical_ids = [normalize_claim(makerspace, row).pk for row in rows]
            # A replacement may already be claimed/completed, or appear twice
            # when both its legacy and current identities were in this batch.
            rows = list(
                _reminders(makerspace).select_for_update(skip_locked=True)
                .filter(pk__in=canonical_ids, state=ReminderSchedule.State.PENDING, remind_at__lte=now)
                .order_by("remind_at", "pk")
            )
        for row in rows:
            row.state = ReminderSchedule.State.CLAIMED
            row.claim_token = uuid4()
            row.claimed_at = now
        updated = _reminders(makerspace).bulk_update(rows, ["state", "claim_token", "claimed_at"])
        if updated != len(rows):
            # RBAC visibility can change while the row locks are held. Never
            # return an in-memory token whose claim was not persisted.
            raise ValidationError(gettext("Reminder makerspace changed while claiming."))
    return tuple(rows)


def complete_reminder(*, makerspace, reminder_id, claim_token, now=None, failed=False):
    """Fenced, idempotent completion; wrong tenants/tokens never change a row."""
    now = utc_time(timezone.now() if now is None else now)
    state = ReminderSchedule.State.FAILED if failed else ReminderSchedule.State.COMPLETED
    if claim_token is None:
        return False
    with _reminder_write(makerspace.pk):
        queryset = _reminders(makerspace).filter(
            pk=reminder_id, makerspace=makerspace, claim_token=claim_token,
        )
        if queryset.filter(state=ReminderSchedule.State.CLAIMED).update(
            state=state, completed_at=now,
        ):
            return True
        return queryset.filter(state=state).exists()


def release_claim(*, makerspace, reminder, retry_at):
    """Give back a claim that handed nothing to the sender: the step is not done and is asked again."""
    if reminder.claim_token is None:
        return
    with _reminder_write(makerspace.pk):
        lock_makerspace(makerspace.pk, role="write", no_key=True)  # the space before its reminder row
        _reminders(makerspace).filter(
            pk=reminder.pk, makerspace=makerspace, claim_token=reminder.claim_token,
            state=ReminderSchedule.State.CLAIMED,
        ).update(state=ReminderSchedule.State.PENDING, claim_token=None, claimed_at=None, remind_at=retry_at)
