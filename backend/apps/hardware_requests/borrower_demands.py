"""What lending demands of the borrower and the items (decision 2401).

The desk handout and the reviewed issue both call `admit_handout_borrower` and `require_handout_items`, so a demand
added there reaches both. Returning never asks. There is no staff override. As in the handout, a pass holder is
admitted by the pass; a contact borrower has no account to admit and is judged as an anonymous visitor.
"""
from django.utils.translation import gettext
from rest_framework.exceptions import APIException

from apps.accounts.account_kind_guards import require_member_account
from apps.groupings.eligibility import EligibilityRefused
from apps.hardware_requests import guest_lending
from apps.hardware_requests.loan_eligibility import OverdueLoanBlock, require_loan_eligible
from apps.hardware_requests.workflow_utils import require_active_borrower
from apps.inventory.event_only import EventOnlyProduct, refuse_event_only
from apps.makerspaces.community_policy import CommunityError
from apps.makerspaces.guest_pass_policy import GuestPassError
from apps.makerspaces.models import MakerspaceMembership
from apps.makerspaces.platform import module_enabled
from apps.presence.guard import (
    MemberPresenceRequired, MembershipPaused, PresenceRequired, WaiverAcceptanceRequired,
)
from apps.separability import equipment_context_bridge as bridge


class ItemArchived(APIException):
    status_code = 409
    default_code = "item_archived"

    def __init__(self, names):
        super().__init__({"code": self.default_code, "detail": gettext(
            "{products} was archived. Someone who manages the inventory can restore it, or cancel this request."
        ).format(products=", ".join(sorted(names)))})


def admit_handout_borrower(makerspace, borrower):
    """The person: a personal account, a current member (not paused or lapsed, waiver accepted, minor rules met,
    checked in) or a pass holder."""
    require_member_account(borrower)
    return guest_lending.admit_borrower(makerspace, borrower)


def require_handout_items(borrower, makerspace, products=(), *, contact_key="", event_bound=False):
    """The items: still lent here, and this borrower may take them. Only an event's own request takes event-only ones."""
    archived = [product.name for product in products if product.is_archived]
    if archived:
        raise ItemArchived(archived)
    if not event_bound:
        refuse_event_only(products)
    require_loan_eligible(borrower, makerspace, products, contact_key=contact_key)


def _demands(request):
    makerspace, borrower = request.makerspace, request.requester
    contact = bool(request.anonymous_idempotency_key_fingerprint)
    account = not contact and borrower is not None and borrower.pk != makerspace.anonymous_requester_id
    if account:
        require_active_borrower(makerspace, borrower)
        if module_enabled(makerspace, "membership"):  # without it nobody holds a membership to ask about
            admit_handout_borrower(makerspace, borrower)
    products = [item.product for item in request.items.filter(accepted_quantity__gt=0).select_related("product")]
    require_handout_items(borrower if account else None, makerspace, products,
                          contact_key=request.anonymous_payload_fingerprint if contact else "",
                          event_bound=bridge.has_event_context(request))


# The first class that fits names the block; a subclass stands before its parent.
_REASONS = (
    (MembershipPaused, "membership_paused"), (MemberPresenceRequired, "membership_required"),
    (WaiverAcceptanceRequired, "waiver_missing"), (PresenceRequired, "not_checked_in"),
    (CommunityError, "minor_rules"), (GuestPassError, "guest_pass"), (EligibilityRefused, "not_eligible"),
    (OverdueLoanBlock, "overdue"), (ItemArchived, "item_archived"), (EventOnlyProduct, "event_only"),
)


def _for_staff(reason):
    """What is missing and who can fix it, where the refusal itself speaks to the borrower."""
    return {
        "membership_required": gettext("The borrower has no active membership here. Someone who manages members "
                                       "can add or reactivate it."),
        "membership_paused": gettext("The borrower's membership is paused. Someone who manages members can resume it."),
        "term_lapsed": gettext("The borrower's membership term has ended. Someone who manages members can renew it."),
        "waiver_missing": gettext("The borrower has to accept the current waiver first: in the app, or on paper "
                                  "at the desk."),
        "not_checked_in": gettext("The borrower is not checked in. Check them in first."),
    }.get(reason)


def require_issue_demands(request):
    """The handout's demands on an accepted request; a refusal carries `block_reason` and speaks to staff."""
    try:
        _demands(request)
    except Exception as exc:
        reason = next((name for kind, name in _REASONS if isinstance(exc, kind)), "borrower_blocked")
        if reason == "membership_required" and MakerspaceMembership.objects.filter(
                makerspace=request.makerspace, user=request.requester, status="active").exists():
            reason = "term_lapsed"  # the membership stands; the lapsed-term rule refused it
        exc.block_reason = reason
        message = _for_staff(reason)
        if not message:
            raise
        refusal = type(exc)(message)
        refusal.block_reason = reason
        raise refusal from exc
