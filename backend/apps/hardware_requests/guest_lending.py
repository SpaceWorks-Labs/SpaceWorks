"""Decision 223 (c): a guest-pass holder in the lending paths.

One module answers every "is this borrower a pass holder, and what may they do" question for
request submit, contextual equipment intake, self-checkout, the desk handout and the reviewed
issue, so the paths cannot drift:

* `admit_borrower` -- members go through the existing guards (and the lapsed-term rule); a
  non-member is admitted only by a live pass whose borrowing mode is not `none`.
* `cap_due` -- an `on_site` pass makes the loan due no later than the pass end. A computed due
  is clamped; a staff-entered one past the pass end is refused (`guest_pass_on_site_only`).
* `guest_issue_gate` -- the reviewed-issue check for a non-member requester: a live pass with
  borrowing, the current waiver, and for `full_with_deposit` the mandatory deposit (the item's
  own deposit; an item with none cannot be taken away by a guest -- `guest_pass_deposit_required`).
* `require_checked_in` -- the reviewed-issue check for members and pass holders alike: asking may be done from
  home, but whoever takes the item is checked in, as for a desk handout (decision 2132).

Per-person accountability is unchanged: the pass holder is the requester of record.
"""
from django.utils.translation import gettext
from apps.accounts.staff_identity import is_person
from apps.makerspaces.guest_pass_policy import GuestPassError, guest_passes_on
from apps.makerspaces.guest_pass_queries import active_pass_for, pass_entitlements
from apps.makerspaces.models import MakerspaceMembership
from apps.makerspaces.opening_hours import previous_close
from apps.makerspaces.platform import module_enabled
from apps.makerspaces.request_access import require_current_term
from apps.makerspaces.waiver_state import active_waiver_for, current_acceptance
from apps.presence.guard import PresenceRequired, WaiverAcceptanceRequired
from apps.presence.guest_guard import open_session, require_borrowing, require_guest_waiver, require_member_or_guest
from apps.separability.registry import runtime_active


def admit_borrower(makerspace, borrower, *, presence=True, planning=False):
    """Admit a member or a pass holder; returns `ActiveMemberPresence` (`.guest_pass` set for a guest)."""
    active = require_member_or_guest(borrower, makerspace, presence=presence, borrow=True, planning=planning)
    if active.guest_pass is None:
        require_current_term(makerspace, active.membership)
    return active


def admit_self_checkout(makerspace, user, *, taking):
    """Self-checkout: a member as before; a pass holder only on an `on_site` pass (the desk takes deposits).

    Returning a tool needs a live pass too but is never gated by the borrowing mode.
    """
    if not taking and getattr(user, "access_status", None) == "restricted":
        active = require_member_or_guest(user, makerspace, return_only=True)
    else:
        active = require_member_or_guest(user, makerspace, borrow=taking)
    if active.guest_pass is None:
        if taking:
            require_current_term(makerspace, active.membership)
    elif taking and pass_entitlements(active.guest_pass).borrow == "full_with_deposit":
        raise GuestPassError("guest_pass_deposit_required",
                             gettext("Taking items away needs a deposit; ask the desk to hand them over."), status_code=403)
    return active


def admit_kiosk_issue(makerspace, user, *, request=None):
    """Check borrowing under the kiosk's tenant and borrower locks, including the products on a receipt."""
    from apps.accounts.account_kind_guards import require_member_account
    from apps.hardware_requests.loan_eligibility import require_loan_eligible

    admit_self_checkout(makerspace, user, taking=True)
    require_member_account(user)
    if request is not None:
        require_loan_eligible(user, makerspace, request.items.values_list("product_id", flat=True))


def _is_member(makerspace, user):
    return MakerspaceMembership.objects.filter(makerspace=makerspace, user=user, status="active").exists()


def borrowing_pass(makerspace, requester, at=None):
    """The live pass when `requester` is a non-member pass holder here, else None."""
    if requester is None or not guest_passes_on(makerspace) or _is_member(makerspace, requester):
        return None
    return active_pass_for(requester, makerspace, at)


def cap_due(makerspace, requester, due, *, at=None, staff_entered=False):
    """`due`, or the pass end when an on-site pass would otherwise outlive itself."""
    guest_pass = borrowing_pass(makerspace, requester, at)
    if guest_pass is None or due is None:
        return due
    ent = pass_entitlements(guest_pass)
    if not ent.on_site_only or due <= ent.due_by:
        return due
    if staff_entered:
        raise GuestPassError("guest_pass_on_site_only",
                             gettext("This guest pass only covers using items on site; the due time cannot be after the pass ends."),
                             status_code=403)
    return _last_open_close(makerspace, guest_pass)


def _last_open_close(makerspace, guest_pass):
    """The pass end, or when it falls in closed hours the close of the last open session inside the window (#227 m14)."""
    end = guest_pass.valid_until
    close = previous_close(makerspace, end)
    return close if close is not None and close > guest_pass.valid_from else end


def _deposit_priced(request):
    """The deposit this loan would owe, or a `guest_pass_deposit_required` refusal when there is none."""
    from apps.hardware_requests.loan_charges_common import fee_exempt, loans_enabled
    from apps.hardware_requests.loan_charges_issue import deposit_quote

    if fee_exempt(request):  # persona-fx-borrowers F2: say why, rather than "no deposit set"
        raise GuestPassError("guest_pass_deposit_required", gettext(
            "Walk-ins are not charged, so this pass type cannot be used for them; choose on-site use or make them a member."),
            status_code=403)
    if not loans_enabled(request.makerspace):
        priced = None  # deposits are not recorded in this space
    else:
        priced = deposit_quote(request)
    if priced is None or priced.total <= 0:
        raise GuestPassError("guest_pass_deposit_required",
                             gettext("A guest must leave a deposit to take items away, and this one has no deposit set."),
                             status_code=403)
    return priced


def require_deposit_possible(request, guest_pass):
    """Desk handout (the request is born issued): refuse a `full_with_deposit` loan that can owe no deposit.

    The deposit itself is raised after commit by the normal `on_request_issued` hook.
    """
    if pass_entitlements(guest_pass).borrow == "full_with_deposit":
        _deposit_priced(request)


def require_guest_deposit(request, actor, guest_pass):
    """`full_with_deposit`: the item's deposit must exist and be settled before the guest takes it away."""
    from apps.hardware_requests.loan_charges_issue import _deposit
    from apps.hardware_requests.models import HardwareRequest
    from apps.hardware_requests.workflow_errors import DepositRequired
    from apps.payments.models import Payment

    if request.status != HardwareRequest.Status.ACCEPTED:
        return None
    payment = _deposit(request, actor, _deposit_priced(request))
    if payment is not None and payment.status == Payment.Status.PENDING:
        raise DepositRequired(payment)
    return payment


def require_checked_in(request):
    """A borrow request may be sent from home, so its issue is where the borrower's check-in is asked for (decision 2132).

    Only where people borrow as members or pass holders: without the membership module nobody can check in.
    """
    makerspace, requester = request.makerspace, request.requester
    if (requester is None or requester.pk == makerspace.anonymous_requester_id or not is_person(requester)
            or not runtime_active("presence")
            or not all(module_enabled(makerspace, key) for key in ("membership", "presence"))):
        return
    if open_session(requester, makerspace) is None:
        raise PresenceRequired()


def require_member_waiver(request):
    """A space may publish a new waiver between the asking and the handover (decision 2400).

    Members only, by the same test as the desk handout; a pass holder's waiver is the guest gate's. The online
    issue asks it inside `admit_borrower`; a replayed offline handover asks it here.
    """
    makerspace, requester = request.makerspace, request.requester
    if (requester is None or requester.pk == makerspace.anonymous_requester_id or not is_person(requester)
            or not module_enabled(makerspace, "membership")):
        return
    membership = MakerspaceMembership.objects.filter(makerspace=makerspace, user=requester, status="active").first()
    waiver = active_waiver_for(makerspace.pk) if membership is not None else None
    if waiver is not None and not current_acceptance(membership, active_waiver=waiver):
        raise WaiverAcceptanceRequired(gettext(
            "The borrower has to accept the current waiver first: in the app, or on paper at the desk."))


def guest_issue_gate(request, actor):
    """Reviewed issue to a non-member: live pass, borrowing, waiver, and the mandatory deposit."""
    guest_pass = guest_issue_pass(request)
    if guest_pass is not None and pass_entitlements(guest_pass).borrow == "full_with_deposit":
        require_guest_deposit(request, actor, guest_pass)
    return guest_pass


def guest_issue_pass(request):
    """The pass a non-member borrows on, refused when it does not allow this. Reads only; the deposit is the gate's."""
    makerspace, requester = request.makerspace, request.requester
    if (requester is None or not is_person(requester) or not guest_passes_on(makerspace)
            or _is_member(makerspace, requester)):
        return None  # anonymous/contact requesters and members are not this gate's business
    guest_pass = active_pass_for(requester, makerspace)
    if guest_pass is None:
        raise GuestPassError("guest_pass_required", gettext("This person is not a member and holds no active guest pass."),
                             status_code=403)
    require_borrowing(guest_pass)
    require_guest_waiver(requester, makerspace, guest_pass)
    return guest_pass
