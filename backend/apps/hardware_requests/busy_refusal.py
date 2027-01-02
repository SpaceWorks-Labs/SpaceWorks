"""A lock wait that ran out (SQLSTATE 55P03) is "busy, try again", never a 500."""
import logging

from django.db import OperationalError
from django.utils.translation import gettext
from rest_framework.response import Response
from rest_framework.views import set_rollback

from apps.core.db import sqlstate
from config.request_id import get_request_id

RETRY_AFTER_SECONDS = 2


def busy_refusal(exc):
    """The 503 for a lock timeout, else None. The person's transaction is rolled back and may be sent again."""
    if not isinstance(exc, OperationalError) or sqlstate(exc) != "55P03":
        return None
    logging.getLogger(__name__).warning("request_lock_timeout")
    set_rollback()
    body = {"detail": gettext("The server is busy with another change. Try again in a moment."), "code": "busy"}
    if get_request_id():
        body["request_id"] = get_request_id()
    return Response(body, status=503, headers={"Retry-After": str(RETRY_AFTER_SECONDS)})
