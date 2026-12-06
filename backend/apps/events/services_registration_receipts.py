"""Keyed staff registration commands: identifiers only in durable receipts.

Read lookup avoids repeating form/key preparation. The locked lookup and insert
share the event transaction, so concurrent retries cannot duplicate effects.
"""
from functools import wraps
from inspect import signature

from django.shortcuts import get_object_or_404
from django.utils.translation import gettext

from .models import EventCommandReceipt, EventRegistration
from .programme.commands import ProgrammeConflict, fingerprint


def command_key(function, values):
    if function.__name__ == "register" and not values.get("staff_registration"):
        return None
    operation = values.get("operation_id") or (values.get("form_payload") or {}).get("operation_id")
    if operation is None:
        return None
    payload = {key: (value.pk if hasattr(value, "_meta") else value)
               for key, value in values.items() if key not in {"actor", "event", "operation_id"}}
    return operation, fingerprint({"command": function.__name__, "payload": payload})


def lookup(function, values, event):
    key = command_key(function, values)
    if key is None:
        return None
    operation, digest = key
    actor = values.get("actor")
    if actor is None:
        return None
    receipt = EventCommandReceipt.objects.filter(event=event, actor=actor, operation_uuid=operation).first()
    if receipt is None:
        return None
    if receipt.request_sha256 != digest:
        raise ProgrammeConflict("idempotency_conflict", gettext("This operation ID was already used."))
    reference = receipt.response_reference
    return get_object_or_404(EventRegistration, event=event, pk=reference["registration_id"])


def registration_receipt(function):
    """Inside event_write: repeat lookup under locks and record in its rollback scope."""
    parameters = signature(function)

    @wraps(function)
    def wrapped(*args, **kwargs):
        bound = parameters.bind(*args, **kwargs)
        bound.apply_defaults()
        values = bound.arguments
        event = values["event"] if "event" in values else values["registration"].event
        replay = lookup(function, values, event)
        if replay is not None:
            return replay
        result = function(*args, **kwargs)
        key = command_key(function, values)
        if key is not None and values.get("actor") is not None:
            operation, digest = key
            EventCommandReceipt.objects.create(event=event, actor=values["actor"], operation_uuid=operation,
                request_sha256=digest, response_reference={"registration_id": result.pk})
        return result
    return wrapped
