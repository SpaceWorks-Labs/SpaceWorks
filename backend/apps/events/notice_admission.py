"""Re-admit an events notice that is emitted after its command committed (decision 583).

A write boundary clears its admission before Django runs ``on_commit`` hooks, so a
hook that creates a notification envelope (a mapped, tenant-encrypted row) would
otherwise fail closed with ``EventsAdmissionRequired``. The hook is not a new
decision: it runs under a fresh read admission for the same event, and a notice
whose event or module is gone by then is simply not sent.
"""
import logging

from django.core.exceptions import ObjectDoesNotExist
from django.http import Http404
from rest_framework.exceptions import APIException

logger = logging.getLogger(__name__)


def run_admitted(event, function):
    """Run ``function`` under a live system admission for ``event``; refuse quietly if it is gone.

    Call it only from an ``on_commit`` hook or a sweep, never inside an outer admission: it clears the grant on exit.
    """
    from apps.encryption.events_admission import clear_grant, strict_active
    if not strict_active():
        return function()
    from .services_write_boundary import read_boundary
    admitted = []
    try:
        with read_boundary(event, actor=None, command="notice_admission.run_admitted",
                           revalidate=lambda fresh: None):
            admitted.append(True)
            try:
                return function()
            finally:
                clear_grant()  # the short admission ends with the call, it never lingers for the scope
    except (APIException, Http404, ObjectDoesNotExist) as exc:
        if admitted:
            raise
        logger.info("events_notice_skipped", extra={"event_id": getattr(event, "pk", None),
                                                    "reason": type(exc).__name__})
        return None
