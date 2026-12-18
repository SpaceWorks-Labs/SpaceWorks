"""One reading of a plan's payment mode, shared by every seam that raises a plan charge or a checkout.

The mode is enforced SERVER-SIDE at each seam (first-term admission charge, staff-opened term, the
renewal charge, the central checkout) -- never only in the UI -- and it is independent of the payments
rail: `hand_only` and `free` behave identically whether `apps.payments_rail` is installed or not.
Charge TRACKING (`charge_tracking_enabled`) stays a separate, orthogonal gate.
"""
from apps.makerspaces.models_membership_rules import PaymentMode


def mode_of(plan):
    """A missing plan (legacy dues with no plan) keeps the shipped behaviour."""
    return (getattr(plan, "payment_mode", None) or PaymentMode.ONLINE_OR_HAND) if plan is not None else PaymentMode.ONLINE_OR_HAND


def is_free(plan):
    return mode_of(plan) == PaymentMode.FREE


def rail_allowed(plan):
    """Whether the online rail may be put behind this plan's charge (never for free or in-hand-only)."""
    return mode_of(plan) == PaymentMode.ONLINE_OR_HAND


def plan_for_payment(payment):
    """The plan a membership-domain payment pays for, or None when it is not plan money."""
    from apps.makerspaces.models import MembershipRequest, MembershipTerm
    from apps.payments.models import Payment

    kind = payment.subject_type
    if kind in (Payment.SubjectType.MEMBERSHIP_TERM, Payment.SubjectType.MEMBERSHIP_TERM_START):
        term = MembershipTerm.objects.select_related("plan").filter(
            pk=payment.subject_id, membership__makerspace_id=payment.makerspace_id,
        ).first()
        return term.plan if term is not None else None
    if kind == Payment.SubjectType.MEMBERSHIP_REQUEST:
        row = MembershipRequest.objects.select_related("selected_plan").filter(
            pk=payment.subject_id, makerspace_id=payment.makerspace_id,
        ).first()
        return row.selected_plan if row is not None else None
    return None


def rail_blocked(payment_id):
    """True when a checkout for this payment must be refused because its plan is paid in hand."""
    from apps.payments.models import Payment

    payment = Payment.objects.only("subject_type", "subject_id", "makerspace_id").filter(pk=payment_id).first()
    if payment is None:
        return False
    from apps.makerspaces.membership_freeze import frozen_payment
    if frozen_payment(payment):
        return True  # decision 980: no online rail for a renewal held by a paused membership
    plan = plan_for_payment(payment)
    return plan is not None and not rail_allowed(plan)


def assert_rail_allowed(payment_id):
    """The one guard every seam that mints a provider intent / order / session for a charge calls first."""
    from apps.payments.stripe_client import PaymentsUnavailable

    if rail_blocked(payment_id):
        raise PaymentsUnavailable("This membership is paid in hand or is paused.")
