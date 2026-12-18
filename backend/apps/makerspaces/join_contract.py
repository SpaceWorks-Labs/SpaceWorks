"""The contract between the join-package lanes (decision 975). STABLE: lanes C and D build against this.

* `JoinOrder` -- `request_first | form_first | direct`, a setting independent of `JoinMode`
  (open / approval / invite_only / vouch / closed) with a per-plan override.
* Request states added to `MembershipRequest.State`: `ACCEPTED_AWAITING_FORM`, `HELD`; fields
  `MembershipRequest.form_due_at`, `hold_note`, `hold_until`, `form_completed_at`.
* Hooks, plain functions called ON COMMIT of the transaction that made the change. Other lanes
  `subscribe(HOOK, fn)` from their own `AppConfig.ready()`; with no subscriber a hook is a no-op, and a
  failing subscriber is logged and never breaks the join flow (fail safe):
    - `on_request_accepted(request)`   staff (or auto-approval) accepted a request-first application
    - `on_form_completed(request)`     the applicant finished the form (either order)
    - `on_membership_activated(membership)`  a join (any order) created or reactivated the membership
* Endpoint names (reverse() names):
    - member  `member-admission-form`       `member/makerspaces/<id>/admission/form`  GET schema + saved answers, PUT answers
    - staff   `admin-membership-request-hold`   POST `makerspaces/<id>/join-requests/<pk>/hold`   {note, until?}
    - staff   `admin-membership-request-unhold` POST `makerspaces/<id>/join-requests/<pk>/unhold`

This module imports no models, so models and every lane may import it at module load.
"""
import logging

from django.db import models, transaction
from django.utils.translation import gettext_noop

logger = logging.getLogger(__name__)


class JoinOrder(models.TextChoices):
    REQUEST_FIRST = "request_first", gettext_noop("Request first, then form")
    FORM_FIRST = "form_first", gettext_noop("Form first")
    DIRECT = "direct", gettext_noop("Direct (automatic)")


ACCEPTED_AWAITING_FORM = "accepted_awaiting_form"
HELD = "held"

HOOK_REQUEST_ACCEPTED = "request_accepted"
HOOK_FORM_COMPLETED = "form_completed"
HOOK_MEMBERSHIP_ACTIVATED = "membership_activated"
HOOKS = (HOOK_REQUEST_ACCEPTED, HOOK_FORM_COMPLETED, HOOK_MEMBERSHIP_ACTIVATED)

MEMBER_FORM_ROUTE_NAME = "member-admission-form"
STAFF_HOLD_ROUTE_NAME = "admin-membership-request-hold"
STAFF_UNHOLD_ROUTE_NAME = "admin-membership-request-unhold"

_subscribers = {hook: [] for hook in HOOKS}


def subscribe(hook, fn):
    """Register `fn(subject)` for a hook; registering the same function twice is a no-op."""
    if hook not in _subscribers:
        raise ValueError(f"Unknown join hook: {hook}")
    if fn not in _subscribers[hook]:
        _subscribers[hook].append(fn)
    return fn


def _fire(hook, subject):
    def run():
        for fn in list(_subscribers[hook]):
            try:
                fn(subject)
            except Exception:  # noqa: BLE001 -- a subscriber must never break a join
                logger.warning("join_hook_failed", extra={"hook": hook, "subject_id": getattr(subject, "pk", None)},
                               exc_info=True)

    transaction.on_commit(run)


def on_request_accepted(request):
    _fire(HOOK_REQUEST_ACCEPTED, request)


def on_form_completed(request):
    _fire(HOOK_FORM_COMPLETED, request)


def on_membership_activated(membership):
    _fire(HOOK_MEMBERSHIP_ACTIVATED, membership)
