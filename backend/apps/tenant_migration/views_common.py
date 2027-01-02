from django.utils.translation import gettext
import logging

from django.core.exceptions import ValidationError as DjangoValidationError
from django.http import Http404
from drf_spectacular.utils import OpenApiResponse
from rest_framework import status
from rest_framework.exceptions import ValidationError as DrfValidationError
from rest_framework.response import Response

from .gate_errors import SourceMigrationGateError
from .insertion_errors import TenantInsertionError
from .preflight import SourcePreflightError
from .protocol_errors import AccountUnlinkable, AddressDiffers, AddressHeldHere, TenantMigrationProtocolError, UploadOffsetMismatchError
from .serializers import FieldValidationErrorSerializer, TypedErrorSerializer

logger = logging.getLogger(__name__)

AUTH_ERRORS = {
    401: OpenApiResponse(response=TypedErrorSerializer, description="Authentication required."),
    403: OpenApiResponse(response=TypedErrorSerializer, description="Superadmin access required."),
    429: OpenApiResponse(response=TypedErrorSerializer, description="Throttle limit exceeded."),
    500: OpenApiResponse(response=TypedErrorSerializer, description="Unexpected migration failure."),
}
NOT_FOUND = OpenApiResponse(response=TypedErrorSerializer, description="Not found.")
CONFLICT = OpenApiResponse(response=TypedErrorSerializer, description="State conflict.")
CANNOT_MOVE = OpenApiResponse(response=TypedErrorSerializer, description=(
    "State conflict, or this server cannot move the space yet: `source_encryption_off` or "
    "`source_preflight_failed`. Nothing was recorded and the space keeps running."))
FIELD_ERRORS = OpenApiResponse(
    response=FieldValidationErrorSerializer, description="Field-keyed validation errors."
)


def protocol_error(exc):
    if isinstance(exc, Http404):
        return Response(
            {"detail": gettext("The import job was not found or has expired."), "code": "not_found"},
            status=status.HTTP_404_NOT_FOUND,
        )
    if isinstance(exc, SourceMigrationGateError):
        return Response(
            {
                "detail": str(exc),
                "code": getattr(exc, "code", "tenant_migration_gate_conflict"),
            },
            status=status.HTTP_409_CONFLICT,
        )
    if isinstance(exc, TenantMigrationProtocolError):
        code = getattr(exc, "code", "tenant_migration_conflict")
        data = {"detail": str(exc), "code": code}
        if isinstance(exc, UploadOffsetMismatchError):
            data["upload_received_bytes"] = exc.upload_received_bytes
        return Response(
            data, status=status.HTTP_409_CONFLICT
        )
    if isinstance(exc, TenantInsertionError):
        return Response(
            {"detail": str(exc), "code": "invalid_archive"},
            status=status.HTTP_400_BAD_REQUEST,
        )
    if isinstance(exc, AccountUnlinkable):
        return Response({"detail": str(exc), "code": exc.code, "account_unlinkable": [str(number) for number in exc.numbers]},
                        status=status.HTTP_400_BAD_REQUEST)
    if isinstance(exc, AddressHeldHere):
        # The ids, as strings, so the console can offer "without address" for exactly these people.
        return Response({"detail": str(exc), "code": exc.code, "address_held": [str(number) for number in exc.numbers]},
                        status=status.HTTP_400_BAD_REQUEST)
    if isinstance(exc, AddressDiffers):
        return Response({"detail": str(exc), "code": exc.code, "address_differs": [str(number) for number in exc.numbers]},
                        status=status.HTTP_400_BAD_REQUEST)
    if isinstance(exc, SourcePreflightError):
        return Response(
            {"detail": exc.detail if exc.code == "source_encryption_off" else str(exc), "code": exc.code},
            status=status.HTTP_409_CONFLICT,
        )
    if isinstance(exc, PermissionError):
        return Response(
            {"detail": str(exc), "code": "permission_denied"},
            status=status.HTTP_403_FORBIDDEN,
        )
    if not isinstance(exc, (DjangoValidationError, DrfValidationError, ValueError)):
        logger.error(
            "tenant_migration_api_failed",
            extra={"exception_type": type(exc).__name__},
        )
        return Response(
            {"detail": gettext("The tenant migration request failed unexpectedly."), "code": "internal_error"},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR,
        )

    code = "invalid_request"
    detail = str(exc)
    drf_detail = getattr(exc, "detail", None)
    if isinstance(drf_detail, dict) and "detail" in drf_detail:
        detail = str(drf_detail["detail"])
    elif isinstance(exc, DjangoValidationError):
        if getattr(exc, "code", None) == "recipient_key_invalid":
            code = exc.code
            detail = str(exc.messages[0])
        values = getattr(exc, "message_dict", {}).get("detail", ())
        if values:
            detail = str(values[0])
    return Response(
        {"detail": detail, "code": code}, status=status.HTTP_400_BAD_REQUEST
    )
