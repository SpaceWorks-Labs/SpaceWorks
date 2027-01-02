"""Recover a legacy WhatsApp cutoff or defer to the live probe barrier.

- Possible-wait evidence comes from the delivery's own processing fields in
  ``has_possible_wait_evidence``. A correlation row alone proves no wait.
- Without evidence, enter the live barrier at any age. Claiming, replacing,
  or first waiting on a probe stores that probe's start plus one window.
  The lease records a fresh claim until the live barrier stores its cutoff.
- With evidence, confirmation strictly before enqueue needs no cutoff. A
  retained probe pending at enqueue supplies its start plus one window.
- With evidence and no retained bound, persist ``unknown`` and skip with
  ``identity_unconfirmed``. A waiter can later own a replacement probe or
  lose its wait marker to a rejection, so a counted attempt also matters.
- A live claim, replacement or wait fills a stored null cutoff. An existing
  finite cutoff stays fixed across attempts and consent resets.
"""
from datetime import timedelta

from django.utils import timezone
from django.utils.dateparse import parse_datetime

PROBE_WINDOW = timedelta(hours=72)
WHATSAPP_PROBE_DEADLINE = "whatsapp_probe_deadline"
WHATSAPP_FRESH_CLAIM = "whatsapp_fresh_claim"
UNKNOWN_PROBE_DEADLINE = "unknown"
UNCLAIMED_PROBE_DEADLINE = object()


class ProbeDeadlineExpired(Exception):
    """A WhatsApp request was stopped before it reached the transport."""


def has_possible_wait_evidence(delivery, *, current_attempt=False):
    # A newly acquired claim increments the counter before any work starts.
    if any((delivery.attempt_count > int(current_attempt), delivery.retryable,
            delivery.ambiguous_count, delivery.quota_reserved_at, delivery.provider_id,
            delivery.accepted_at, delivery.failed_at)):
        return True
    # Quiet hours alone can schedule a wake-up without processing the delivery.
    quiet_wakeup = delivery.last_error == "quiet_hours" and delivery.next_attempt_at is not None
    return bool(delivery.last_error or delivery.next_attempt_at) and not quiet_wakeup


def legacy_probe_deadline(delivery, probe, *, current_attempt=False):
    if not has_possible_wait_evidence(delivery, current_attempt=current_attempt):
        return UNCLAIMED_PROBE_DEADLINE
    enqueued = delivery.created_at
    if probe is not None:
        started = probe.probe_started_at
        confirmed = probe.confirmed_at
        if probe.state == "confirmed" and confirmed is not None and confirmed < enqueued:
            return None
        if started is not None:
            probe_deadline = started + PROBE_WINDOW
            pending_at_enqueue = started <= enqueued < probe_deadline and (confirmed is None or enqueued <= confirmed)
            if pending_at_enqueue:
                return probe_deadline.isoformat()
    return UNKNOWN_PROBE_DEADLINE


def probe_deadline_passed(snapshot, *, now=None):
    return _cutoff_passed(snapshot.get(WHATSAPP_PROBE_DEADLINE), now=now)


def assert_before_cutoff(cutoff):
    """Enforce the cutoff at request dispatch.

    When dispatch starts before the cutoff, preparation inside the transport,
    such as multipart encoding, can finish after it, as can network transit.
    A dispatched request's provider result is authoritative and is always recorded.
    """
    if _cutoff_passed(cutoff):
        raise ProbeDeadlineExpired


def _cutoff_passed(cutoff, *, now=None):
    if cutoff is None:
        return False
    try:
        deadline = parse_datetime(cutoff) if isinstance(cutoff, str) else None
    except ValueError:
        return True
    return deadline is None or timezone.is_naive(deadline) or deadline <= (now or timezone.now())
