import logging

from django.utils.translation import gettext
from rest_framework import status
from rest_framework.response import Response


logger = logging.getLogger(__name__)


def storage_unavailable_response(detail="Storage is unavailable."):
    logger.warning("storage_request_failed", extra={"error_code": "storage_unavailable"})
    return Response(
        {"detail": detail, "code": "storage_unavailable"},
        status=status.HTTP_503_SERVICE_UNAVAILABLE,
    )


def unusable_response(reason):
    """Staff opened a photo whose stored file did not pass the checks (`receipt_recovery`)."""
    detail = {
        "invalid_image": gettext("This file cannot be used: it is not a valid image or document."),
        "size_changed": gettext("This file cannot be used: its size is not the size of the accepted file."),
        "not_accepted": gettext("This file cannot be used: it is not proven to be the accepted photo."),
        "size_invalid": gettext("This file cannot be used: it is empty or over the size limit."),
    }.get(reason, gettext("This file cannot be used: it did not pass the checks."))
    return Response({"detail": detail, "code": "evidence_unusable"}, status=status.HTTP_409_CONFLICT)
