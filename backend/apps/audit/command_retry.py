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
    lookup = lookup or {"target_type": target._meta.label_lower, "target_id": str(target.pk)}
    prior = AuditLog.objects.filter(makerspace_id=target.makerspace_id, action__in=actions,
                                    meta__retry_key=identity, **lookup).first()
    if prior is not None and prior.meta["retry_digest"] != digest:
        raise IdempotencyConflict()
    return prior, {"retry_key": identity, "retry_digest": digest}
