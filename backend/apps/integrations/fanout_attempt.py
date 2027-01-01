"""Retry state and legacy envelope keys for one deferred fan-out attempt."""

from contextlib import contextmanager, nullcontext
from contextvars import ContextVar
from uuid import NAMESPACE_URL, UUID, uuid4, uuid5

from django.db import transaction

_current = ContextVar("fanout_attempt", default=None)
_shell = ContextVar("fanout_shell", default=None)


def job_transaction(function):
    """One transaction per job, except one marked ``fanout_autonomous``: that job commits its own steps
    and is safe to repeat, so it can call a provider with no lock held."""
    return nullcontext() if getattr(function, "fanout_autonomous", False) else transaction.atomic()


@contextmanager
def attempt(envelope_id, job):
    destinations = dict(job.get("destinations", {}))
    recipients = {key: dict(value) for key, value in job.get("recipients", {}).items()}
    current = {"id": envelope_id, "attempts": job["attempts"], "destinations": destinations, "recipients": recipients}
    if job["attempts"] <= 1:
        current["legacy_rooms"] = {}
    token = _current.set(current)
    try:
        yield destinations
    finally:
        _current.reset(token)


@contextmanager
def holding_shell(function, envelope_id):
    """The job envelope the running job writes again at its end, inside the same transaction.

    It is older than every envelope the job creates, so a job that locks envelopes takes it together with
    them (``lock_delivery_envelopes``). A ``fanout_autonomous`` job ends in a transaction of its own."""
    token = _shell.set(None if getattr(function, "fanout_autonomous", False) else envelope_id)
    try:
        yield
    finally:
        _shell.reset(token)


def held_shell_id():
    return _shell.get()


def current_envelope_id():
    current = _current.get()
    return current["id"] if current is not None else None


def attempts_so_far():
    """This attempt included; 1 outside a job."""
    current = _current.get()
    return current["attempts"] if current is not None else 1


def destination_outcomes():
    current = _current.get()
    return current["destinations"] if current is not None else None


def recipient_outcomes():
    current = _current.get()
    return current["recipients"] if current is not None else {}


def stable_event_key(destination_id):
    """Reuse a room shell and its delivery markers on every replay."""
    current = _current.get()
    if current is None:
        return uuid4()
    if "legacy_rooms" not in current:
        current["legacy_rooms"] = _legacy_room_keys(current["id"])
    if destination_id in current["legacy_rooms"]:
        return current["legacy_rooms"][destination_id]
    return uuid5(NAMESPACE_URL, f"spaceworks:fanout:{current['id']}:destination:{destination_id}")


def _legacy_room_keys(job_id):
    """Recover existing ordinal shells by their stored tenant before minting new keys."""
    from apps.tenant_rls.context import capability_context
    from .models_contract import NotificationEnvelope

    rooms = {}
    batch_size = 32
    with capability_context("notification_fanout", label="notification_fanout.legacy_room_keys"):
        first = 1
        while True:
            keys = [f"legacy:{uuid5(NAMESPACE_URL, f'spaceworks:fanout:{job_id}:{index}')}"
                    for index in range(first, first + batch_size)]
            existing = list(NotificationEnvelope.objects.filter(dedup_key__in=keys).order_by("pk")
                            .values_list("makerspace_id", "dedup_key"))
            if not existing:
                return rooms
            for tenant_id, key in existing:
                rooms.setdefault(tenant_id, UUID(key.removeprefix("legacy:")))
            first += batch_size
