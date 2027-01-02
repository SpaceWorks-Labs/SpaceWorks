"""One change per Idempotency-Key, remembered in the audit entry the change writes anyway.

The caller holds the row lock of ``target``, so two sends of one press meet here one after the other: the second one
finds the entry of the first and changes nothing. No table of its own; only keyed hashes are stored.
"""

import json

from django.utils.crypto import salted_hmac
from django.utils.translation import gettext
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter
from rest_framework.exceptions import APIException, ValidationError

from .models import AuditLog

#: On the answer to a repeat: when the change was first booked. The first answer never carries it (stock-once-r2 F1).
REPEAT_HEADER = "Idempotency-Replayed"
REPEAT_PARAMETER = OpenApiParameter(
    REPEAT_HEADER, OpenApiTypes.DATETIME, OpenApiParameter.HEADER, response=True,
    description="Only on the answer to a repeated Idempotency-Key: nothing was booked now, and this is when it was.")
#: The OpenAPI parameters of a route that books once per key.
KEYED = [OpenApiParameter(
    "Idempotency-Key", {"type": "string", "maxLength": 64}, OpenApiParameter.HEADER,
    description="Optional key of one change. The same person sending the same body again books nothing and gets the first "
                "answer; another body under the same key is 409 idempotency_conflict."), REPEAT_PARAMETER]


def sent_key(request):
    return request.headers.get("Idempotency-Key", "")


def repeated(row, booked_at):
    """Say on a returned row that it was booked by an earlier send; the view passes it on with `mark_repeat`."""
    row.repeat_of = booked_at
    return row


def mark_repeat(response, row):
    booked_at = getattr(row, "repeat_of", None)
    if booked_at is not None:
        response[REPEAT_HEADER] = booked_at.isoformat()
    return response


class IdempotencyConflict(APIException):
    status_code = 409

    def __init__(self):
        super().__init__({
            "code": "idempotency_conflict",
            "detail": gettext("That Idempotency-Key was used for a different change."),
        })


def mutation_retry(target, *, actor, key, actions, payload, area, lookup=None):
    """The entry this key already wrote (or None), and the fields to store with a new one.

    ``lookup`` finds the entries of ``target`` when the change is audited under another row, such as a ledger line.
    ``target`` is the locked row the key belongs to; for money that belongs to no row it is the space itself.
    """
    key = (key or "").strip()
    if not key:
        return None, {}
    if len(key) > 64:
        raise ValidationError({"code": "idempotency_key_invalid", "detail": gettext("The Idempotency-Key is too long.")})
    scope = f"{target._meta.label_lower}:{target.pk}"
    identity = salted_hmac(f"{area}-retry-key:{scope}", key, algorithm="sha256").hexdigest()
    digest = salted_hmac(f"{area}-retry-intent", json.dumps([actor.pk, payload], sort_keys=True),
                         algorithm="sha256").hexdigest()
    if lookup is None:
        lookup = {"target_type": target._meta.label_lower, "target_id": str(target.pk)}
    prior = AuditLog.objects.filter(makerspace_id=getattr(target, "makerspace_id", target.pk), action__in=actions,
                                    meta__retry_key=identity, **lookup).first()
    if prior is not None and prior.meta["retry_digest"] != digest:
        raise IdempotencyConflict()
    return prior, {"retry_key": identity, "retry_digest": digest}


def booked_before(rows, target, **change):
    """`mutation_retry` for a change that creates one audited row: that row if this key made it already, and the fields."""
    prior, retry = mutation_retry(target, **change)
    return (None if prior is None else repeated(rows.get(pk=prior.target_id), prior.created_at)), retry


def intent(values):
    """A parsed body as text, so an amount, a date and a row all compare the same way on the next send."""
    return {name: str(getattr(value, "pk", value)) for name, value in values.items()}
