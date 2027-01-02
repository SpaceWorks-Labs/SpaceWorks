"""Durable retries for member submissions and staff handouts."""

import hashlib
import json
from dataclasses import dataclass

from django.core.serializers.json import DjangoJSONEncoder
from django.utils.translation import gettext
from drf_spectacular.utils import OpenApiParameter
from rest_framework.exceptions import APIException

from apps.hardware_requests.models import HardwareRequest
from apps.hardware_requests.workflow_errors import RequestValidationError


IDEMPOTENCY_HEADER = OpenApiParameter(
    "Idempotency-Key", {"type": "string", "maxLength": 64}, OpenApiParameter.HEADER,
    description="Optional client key of up to 64 characters. The same actor and payload in this makerspace replay the original operation. Changed intent returns 409 idempotency_key_reused.",
)
RETURN_IDEMPOTENCY_HEADER = OpenApiParameter(
    "Idempotency-Key", {"type": "string", "maxLength": 128}, OpenApiParameter.HEADER,
    description="Optional client key of up to 128 characters. The same actor and return replays the original result. A different return under the same key returns 409 invalid_transition.",
)


class IdempotencyKeyReused(APIException):
    status_code = 409

    def __init__(self):
        super().__init__({
            "code": "idempotency_key_reused",
            "detail": gettext("This Idempotency-Key was already used with a different payload."),
        })


def _fingerprint(data):
    encoded = json.dumps(data, sort_keys=True, cls=DjangoJSONEncoder, separators=(",", ":"))
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class SubmissionKey:
    key: str
    payload: str

    @classmethod
    def parse(cls, key, *, actor, operation, payload):
        if not key:
            return None
        if len(key) > 64 or not key.isascii() or any(not 33 <= ord(char) <= 126 for char in key):
            raise RequestValidationError(
                gettext("Idempotency-Key must contain up to 64 visible ASCII characters."),
                code="invalid_idempotency_key",
            )
        return cls(_fingerprint([operation, actor.pk, key]), _fingerprint(payload))

    def replay(self, makerspace):
        prior = HardwareRequest.objects.filter(
            makerspace=makerspace, submission_key_fingerprint=self.key,
        ).first()
        if prior is not None and prior.submission_payload_fingerprint != self.payload:
            raise IdempotencyKeyReused()
        return prior

    def record(self, request):
        request.submission_key_fingerprint = self.key
        request.submission_payload_fingerprint = self.payload
        request.save(update_fields=["submission_key_fingerprint", "submission_payload_fingerprint"])
