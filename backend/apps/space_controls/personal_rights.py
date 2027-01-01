"""Ending something about yourself works in a paused and in a read-only space (aud-security-3-r6 F1).

Neither state ends by itself, so a refusal would hold a person for as long as the operator likes. Leaving, withdrawing a
consent, giving up a handle, asking for erasure and unsubscribing create nothing for the space and protect the person. Giving a consent or
switching a message on stays refused. A person also downloads the copy of their data that the platform operator prepared for
them; ``data_export.paused_download`` refuses every other file in a paused space (decision 2365). The person still needs what the view always asks for, and the audit row is written.

A space that is frozen for a move or a backup still refuses: that check comes before these states (``gate_runtime``).
"""
import json
from contextlib import contextmanager, nullcontext

from django.utils.translation import gettext

from apps.space_controls import write_policy

#: view name -> the method that only ends something, or fetches the person's own prepared file
ROUTES = {
    "member-account-leave": "POST",
    "member-account-cancel": "POST",
    "member-membership-consents": "DELETE",
    # Giving up a handle also hides the public profile and withdraws that consent (account route and per-space route).
    "member-global-profile-handle": "DELETE",
    "member-profile-handle": "DELETE",
    "member-erasure-requests": "POST",
    "member-guardian-consent-revoke": "POST",
    "member-guardian-leave": "POST",
    "one-click-unsubscribe": "POST",
    "member-subject-export-download": "POST",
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


def refusal_detail(exc, view_name):
    """What a refusal says. A member of a paused space also reads how to get a copy of their data (decision 2365)."""
    from apps.space_controls.errors import SpaceSuspended

    if exc.code != SpaceSuspended.code or not (view_name or "").startswith("member-"):
        return str(exc)
    from apps.operations.legal_pages import resolve

    contact = resolve("imprint")["markdown"]
    return " ".join(filter(None, [
        gettext("This space is paused by the platform operator."),
        gettext("You can still have a copy of your data. Ask the operator of this platform for it."),
        gettext("You find their contact in the imprint of this platform.") if contact else "",
    ]))
