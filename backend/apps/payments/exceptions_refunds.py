"""Typed refund errors shared by the core ledger and the online rail."""

from django.utils.translation import gettext
from rest_framework.exceptions import APIException


class RefundNotAllowed(APIException):
    status_code = 400

    def __init__(self, detail, code="refund_not_allowed"):
        self.detail = {"detail": detail, "code": code}


class RefundProviderFailure(APIException):
    status_code = 502

    def __init__(self, refund):
        self.detail = {
            "detail": gettext("The payment provider rejected the refund."),
            "code": "refund_provider_failed", "refund_id": refund.pk,
        }


class RefundCaseConflict(APIException):
    """A refund case cannot take this decision in its current state (409)."""

    status_code = 409

    def __init__(self, detail, code, **extra):
        self.detail = {"detail": detail, "code": code, **extra}
