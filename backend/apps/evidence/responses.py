import logging

from rest_framework import status
from rest_framework.response import Response


logger = logging.getLogger(__name__)


def storage_unavailable_response(detail="Storage is unavailable."):
    logger.warning("storage_request_failed", extra={"error_code": "storage_unavailable"})
    return Response(
        {"detail": detail, "code": "storage_unavailable"},
        status=status.HTTP_503_SERVICE_UNAVAILABLE,
    )