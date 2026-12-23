"""Decision 977 "Who can use loans", asked by every loan entry point (SECURITY-REVIEW-JOIN F-2).

Request submit, QR self-checkout and the staff direct handout all go through here so no route can lend around the
policy. An account-less contact borrower is judged as an anonymous visitor, exactly as request submit judges one.
Decision 2130 adds one space-local rule: a borrower holding a loan here that is overdue by the policy's
`block_new_loans_after_overdue_days` (0 = off) gets no new loan here until it comes back.
"""
from datetime import timedelta

from django.utils import timezone
from django.utils.translation import gettext
from rest_framework.exceptions import PermissionDenied

from apps.accounts.principal_guards import is_anonymous_requester
from apps.groupings import eligibility

BORROW = {"purpose": "borrow"}


class OverdueLoanBlock(PermissionDenied):
    default_code = "overdue_block"

    def __init__(self):
        super().__init__({"detail": gettext("Return the overdue loan first. New loans are paused until it is back."),
                          "code": "overdue_block"})


def require_loan_eligible(actor, makerspace, products=(), *, contact_key=""):
    """Refuse (403 `eligibility_refused`) unless `actor` may borrow; per-product overrides apply to `products`."""
    keys = [f"product:{getattr(p, 'pk', p)}" for p in products] or [""]
    for key in keys:
        eligibility.require(actor, makerspace, "loan", key, BORROW)
    require_no_overdue_block(actor, makerspace, contact_key=contact_key)


def require_no_overdue_block(actor, makerspace, *, contact_key=""):
    """403 `overdue_block` while the borrower has a loan in THIS space overdue by at least N days (decision 2130).

    An account-less borrower is named by `contact_key`, the confirmed-email fingerprint (decision 2189). Pass it only
    after the contact is confirmed. The shared anonymous principal is never matched: its loans are everybody's.
    """
    from apps.hardware_requests.constants import ACTIVE_LOAN_STATUSES
    from apps.hardware_requests.models import HardwareRequest, PublicToolLoan
    from apps.makerspaces.models_loan_policy import MakerspaceLoanPolicy

    if contact_key:
        mine, loans = ({"anonymous_payload_fingerprint": contact_key},
                       {"request__anonymous_payload_fingerprint": contact_key})
    elif actor is None or not getattr(actor, "pk", None) or is_anonymous_requester(actor):
        return
    else:
        mine = loans = {"requester": actor}
    days = MakerspaceLoanPolicy.for_makerspace(makerspace).block_new_loans_after_overdue_days
    if not days:
        return
    cutoff = timezone.now() - timedelta(days=days)
    if HardwareRequest.objects.filter(makerspace=makerspace, status__in=ACTIVE_LOAN_STATUSES,
                                      return_due_at__lte=cutoff, **mine).exists() or PublicToolLoan.objects.filter(
            makerspace=makerspace, status=PublicToolLoan.Status.CHECKED_OUT, due_at__lte=cutoff, **loans).exists():
        raise OverdueLoanBlock()
