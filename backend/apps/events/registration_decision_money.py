"""The money of a person whom staff reject, or accept again after that.

A place of a paid order can wait for approval or stand on the waiting list. Rejecting it ends the place,
so it owes back what a cancellation owes (the event's refund policy); staff decide the case.
Without a policy the space that took the place away offers the whole rest (decision 2396).
"""

from django.utils.translation import gettext

from apps.payments.models import Payment, RefundCase

from .models import EventRegistration
from .orders_errors import OrderRefused


def who_ended(registration):
    """"event": the space cancelled the event. "space": staff took this place away. None: the person did,
    the system did, or it was decided before 1.0.0 recorded this: such a place may be settled already."""
    from apps.audit.models import AuditLog

    action = {EventRegistration.Status.REJECTED: "event.registration_rejected",
              EventRegistration.Status.CANCELLED: "event.registration_cancelled"}.get(registration.status)
    if action is None:
        return None
    meta = AuditLog.objects.filter(
        makerspace_id=registration.event.makerspace_id, action=action,
        target_type="events.eventregistration", target_id=str(registration.pk),
    ).order_by("-created_at", "-pk").values_list("meta", flat=True).first()
    return (meta or {}).get("ended_by")


def after_rejection(event, registration, actor):
    from .services_lifecycle import _cancel_open_charges_after_commit

    # An open charge of the person's own is kept: accepting them again asks for that same charge. Its page closes.
    if Payment.objects.filter(makerspace=event.makerspace, subject_type=Payment.SubjectType.EVENT_REGISTRATION,
                                  subject_id=registration.pk, status=Payment.Status.PENDING).exists():
        from apps.payments.unplaced_checkout import close_after_commit
        close_after_commit(event.makerspace_id, registration.pk, actor)
    else:
        _cancel_open_charges_after_commit(event, actor, registration_ids=(registration.pk,))


def before_reacceptance(registration, actor):
    """Take the offered refund back, or refuse when the place has ended or the money is on its way."""
    from apps.payments.refund_case_money import about
    from apps.payments.services_refund_cases import void_reversed_due_case

    from .models import EventOrderSeat
    from .orders_money_back import require_place_money
    from .place_money import place_money

    require_place_money(registration)
    reason = RefundCase.ReasonCode.REGISTRATION_CANCELLED
    seat = getattr(registration, "order_seat", None)
    ended = seat is not None and seat.status == EventOrderSeat.Status.VOID
    if seat is None:
        for charge in place_money(registration):
            void_reversed_due_case(charge.payment, reason_code=reason, actor=actor, reason="registration_reaccepted")
            ended = ended or RefundCase.objects.filter(about(reason), payment=charge.payment).exclude(
                status__in=(RefundCase.Status.VOID, RefundCase.Status.DECLINED)).exists()
    if ended:
        raise OrderRefused("place_refunded", gettext(
            "The money for this place is being given back, so this person cannot be accepted again."))
