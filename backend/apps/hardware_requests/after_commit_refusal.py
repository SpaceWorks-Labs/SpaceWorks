"""An error out of an after-commit hook: the change IS saved, so "try again" could do it twice.

Django runs `transaction.on_commit` work once the rows are written. When one of those hooks raises, the error reaches
the view like any other, although nothing can be rolled back any more, and the hooks behind it are dropped. The answer
is a 500 with its own code, never a 503 or a refusal: clients and proxies repeat a 503 by themselves.
"""
import logging
import os

from django.utils.translation import gettext
from rest_framework.response import Response

from config.request_id import get_request_id

CODE = "saved_follow_up_delayed"
_DJANGO_BASE = os.path.join("django", "db", "backends", "base", "base.py")
# `on_commit` itself runs the work at once when no transaction is open: the earlier writes are saved then too.
_HOOK_RUNNERS = {"run_and_clear_commit_hooks", "on_commit"}


def raised_after_commit(exc):
    """True when `exc` came out of work that Django ran after the commit."""
    step = exc.__traceback__
    while step is not None:
        code = step.tb_frame.f_code
        if step.tb_next is not None and code.co_name in _HOOK_RUNNERS and code.co_filename.endswith(_DJANGO_BASE):
            return True
        step = step.tb_next
    return False


def after_commit_refusal(exc, context):
    """The "saved, but delayed" answer for an error raised after the commit, else None."""
    if not raised_after_commit(exc):
        return None
    request, view = (context or {}).get("request"), (context or {}).get("view")
    match = getattr(request, "resolver_match", None)
    logging.getLogger(__name__).error("after_commit_step_failed", exc_info=exc, extra={
        "action": type(view).__name__ if view is not None else "", "method": getattr(request, "method", ""),
        "route": getattr(match, "route", ""), "error_class": type(exc).__name__,
    })
    body = {"detail": gettext("Your change is saved, but a follow-up step is delayed. Check before you try again."),
            "code": CODE}
    if get_request_id():
        body["request_id"] = get_request_id()
    return Response(body, status=500)
