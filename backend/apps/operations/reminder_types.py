"""Reminder contracts shared by the registry and its explicit domain sources."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, tzinfo
from typing import TYPE_CHECKING, Callable, Iterable

if TYPE_CHECKING:
    from apps.integrations.notify import NotificationResult

from apps.makerspaces.models import Makerspace
from apps.operations.models_reminders import ReminderSchedule


@dataclass(frozen=True)
class ReminderSubject:
    subject: str
    kind: str
    due_at: datetime
    # Signed integral seconds; callers translate their policy's hours/days once.
    offsets: tuple[int, ...] = (0,)


def superseded(offset, offsets, due_at, now):
    """A later step of the same item is already due: only that one is sent (decision 2398)."""
    return any(other > offset and due_at + timedelta(seconds=other) <= now for other in offsets)


@dataclass(frozen=True)
class ReminderMessage:
    title: str
    event: str
    body: str = ""
    level: str = "info"
    url_path: str = ""


@dataclass(frozen=True)
class ReminderSource:
    key: str
    module: str
    discover: Callable[[Makerspace, datetime, int, tzinfo], Iterable[ReminderSubject]]
    build: Callable[[Makerspace, ReminderSchedule, datetime, tzinfo], ReminderMessage | None]
    feature: str | None = None
    # None keeps the staff-inbox emitter. A dispatcher may return delivery results;
    # legacy callbacks returning None count attempts because they have no receipt.
    dispatch: Callable[[Makerspace, ReminderSchedule, ReminderMessage, datetime, tzinfo], NotificationResult | None] | None = None
    requires_notifications: bool = True
    # Member mail waits out the space's quiet hours unscheduled: a held mail could be dropped unsent.
    waits_for_quiet_hours: bool = False
    # False for a source with its own outbox that cannot run inside the claim: its claim is a lease.
    hands_over_in_claim: bool = True
    # True when a failed send is already recorded and retried by that outbox, so the step itself is over.
    failure_is_final: bool = False
    # Upgrade a locked pending candidate before committing its permanent claim.
    # Return the canonical schedule; the claim service locks/rechecks it again.
    normalize_claim: Callable[[Makerspace, ReminderSchedule], ReminderSchedule] | None = None
