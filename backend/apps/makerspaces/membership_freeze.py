"""Membership pause (freeze): the read side every charge seam and access check asks (decision 980).

`is_frozen` is deliberately cheap and inert while the `membership` module or the `membership.freeze` switch is
off, so switching the feature off never leaves a member stuck: the rows are kept, nothing is enforced.
"""
from django.utils.translation import gettext
from rest_framework import status
from rest_framework.exceptions import APIException

from apps.makerspaces.models_membership_freeze import MembershipFreeze
from apps.makerspaces.platform import feature_enabled, module_enabled

FEATURE = "membership.freeze"
SELF_SERVICE_FEATURE = "membership.freeze_self_service"
#: A pause cannot be set further out than this many days; longer breaks should end the membership.
MAX_PAUSE_DAYS = 366


class PausesActive(APIException):
    """409: `membership.freeze` cannot be switched off while any membership in the space is paused."""
    status_code = status.HTTP_409_CONFLICT
    default_code = "pauses_active"

    def __init__(self, count, memberships):
        super().__init__({"detail": gettext("Resume every paused membership before turning membership pause off."),
                          "code": "pauses_active"}, "pauses_active")
        # DRF coerces constructor values into strings. These are response data.
        self.detail.update(count=count, memberships=memberships)


def pauses_blocking_switch_off(space_id, new_features):
    """`(count, first 50 membership ids)` of live pauses that block `new_features` (no `membership.freeze`)."""
    if not space_id or FEATURE in set(new_features or []):
        return 0, []
    from apps.makerspaces.models import Makerspace
    stored = Makerspace.objects.filter(pk=space_id).values_list("enabled_features", flat=True).first()
    if FEATURE not in set(stored or []):
        return 0, []
    rows = MembershipFreeze.objects.filter(makerspace_id=space_id, status=MembershipFreeze.Status.ACTIVE)
    return rows.count(), list(rows.order_by("membership_id").values_list("membership_id", flat=True)[:50])


def freeze_on(makerspace):
    return module_enabled(makerspace, "membership") and feature_enabled(makerspace, FEATURE)


def active_freeze(membership):
    return MembershipFreeze.objects.filter(
        membership_id=getattr(membership, "pk", membership), status=MembershipFreeze.Status.ACTIVE).first()


def is_frozen(membership):
    """True when the membership is paused AND the pause feature is live for its space."""
    space = membership.makerspace
    return freeze_on(space) and MembershipFreeze.objects.filter(
        membership_id=membership.pk, status=MembershipFreeze.Status.ACTIVE).exists()


def frozen_payment(payment):
    """True for a renewal / term-start charge whose membership is paused (no online rail is minted for it)."""
    from apps.makerspaces.models import MembershipTerm
    from apps.payments.models import Payment

    if payment.subject_type not in (Payment.SubjectType.MEMBERSHIP_TERM, Payment.SubjectType.MEMBERSHIP_TERM_START):
        return False
    term = MembershipTerm.objects.select_related("membership__makerspace").filter(
        pk=payment.subject_id, membership__makerspace_id=payment.makerspace_id,
    ).first()
    return term is not None and is_frozen(term.membership)


def freeze_notices(membership, now):
    """Dashboard notices at pause and resume, derived from the member's OWN freeze rows (never a shared table)."""
    from datetime import timedelta

    from django.utils.translation import gettext

    from apps.makerspaces.local_time import to_local

    if not freeze_on(membership.makerspace):
        return []
    feed = []
    rows = MembershipFreeze.objects.filter(membership_id=membership.pk).order_by("-starts_at")[:3]
    for row in rows:
        if row.status == MembershipFreeze.Status.ACTIVE:
            when = to_local(membership.makerspace, row.resume_at).date().isoformat()
            feed.append({
                "level": "warning", "event": "membership_paused",
                "title": gettext("Your membership is paused"),
                "body": gettext("It resumes on %(date)s. Until then you cannot borrow, book, use machines or check in, and nothing is charged.")
                % {"date": when},
            })
        elif row.resumed_at and now - row.resumed_at <= timedelta(days=14):
            feed.append({
                "level": "info", "event": "membership_resumed",
                "title": gettext("Your membership has resumed"),
                "body": gettext("Your term was moved later by the time you were paused."),
            })
    return feed
