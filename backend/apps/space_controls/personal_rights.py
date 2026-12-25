"""Ending something about yourself works in a paused and in a read-only space (aud-security-3-r6 F1).

Neither state ends by itself, so a refusal would hold a person for as long as the operator likes. Leaving, withdrawing a
consent, asking for erasure and unsubscribing create nothing for the space and protect the person. Giving a consent or
switching a message on stays refused. The person still needs what the view always asks for, and the audit row is written.

A space that is frozen for a move or a backup still refuses: that check comes before these states (``gate_runtime``).
"""
import json
from contextlib import contextmanager, nullcontext

from apps.space_controls import write_policy

#: view name -> the method that only ends something
ROUTES = {
    "member-account-leave": "POST",
    "member-account-cancel": "POST",
    "member-membership-consents": "DELETE",
    "member-erasure-requests": "POST",
    "member-guardian-consent-revoke": "POST",
    "member-guardian-leave": "POST",
    "one-click-unsubscribe": "POST",
}
#: view name -> (method, field, the one value that only ends something)
BODY_ROUTES = {
    "member-messaging-consent": ("POST", "action", "opted_out"),
    "member-preferences": ("PATCH", "enabled", False),
}


def http_context(request, view_name):
    """The write context of one unsafe request, inside ``write_policy.http_context``."""
    return leaving() if _only_ends(request, view_name) else nullcontext()


def _only_ends(request, view_name):
    if view_name in ROUTES:
        return request.method == ROUTES[view_name]
    method, field, value = BODY_ROUTES.get(view_name, (None, None, None))
    if request.method != method or request.content_type != "application/json":
        return False
    try:
        body = json.loads(request.body)
    except Exception:  # unreadable, too large or not JSON: the ordinary rules, and the view's own answer
        return False
    return isinstance(body, dict) and type(body.get(field)) is type(value) and body[field] == value


@contextmanager
def leaving():
    """Account deletion holds this for its check and for the request, so the two cannot disagree."""
    from apps.makerspaces.servability import admitting_paused

    with write_policy.permitted(write_policy.BOTH), admitting_paused():
        yield
