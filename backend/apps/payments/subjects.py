"""Resolve payment subjects snapshot-first, then by owner-checked live lookup.

Snapshots preserve the title charged at creation even when live event and space names are
edited; the generic subject display is the final fallback after a purge or ownership mismatch.
"""

from django.utils.translation import gettext

from apps.payments.models import Payment

RENEWAL_SNAPSHOT_PREFIX = "Membership renewal: "


def render_renewal_snapshot(snapshot):
    """Translate the system heading while preserving the frozen, space-authored plan name."""
    if snapshot.startswith(RENEWAL_SNAPSHOT_PREFIX):
        return gettext("Membership renewal: {plan}").format(plan=snapshot[len(RENEWAL_SNAPSHOT_PREFIX):])
    if not snapshot or snapshot == "Membership renewal":
        return gettext("Membership renewal")
    return snapshot


def resolve_subject_labels(payments):
    rows = list(payments)
    labels = {}
    by_type = {
        subject_type: {
            payment.subject_id
            for payment in rows
            if payment.subject_type == subject_type
        }
        for subject_type in Payment.SubjectType.values
    }

    if ids := by_type[Payment.SubjectType.MACHINE_SERVICE_REQUEST]:
        from apps.machines.models import MachineServiceRequest

        for subject_id, title, makerspace_id in MachineServiceRequest.objects.filter(
            pk__in=ids
        ).values_list("pk", "title", "makerspace_id"):
            labels[(Payment.SubjectType.MACHINE_SERVICE_REQUEST, subject_id)] = (
                title,
                makerspace_id,
                None,
            )
    if ids := by_type[Payment.SubjectType.BOOKING]:
        from apps.bookings.models import Booking

        for subject_id, name, makerspace_id in Booking.objects.filter(
            pk__in=ids
        ).values_list("pk", "space__name", "space__makerspace_id"):
            labels[(Payment.SubjectType.BOOKING, subject_id)] = (
                name,
                makerspace_id,
                None,
            )
    if ids := by_type[Payment.SubjectType.EVENT_REGISTRATION]:
        from apps.events.models import EventRegistration

        for (
            subject_id,
            title,
            makerspace_id,
            member_id,
        ) in EventRegistration.objects.filter(pk__in=ids).values_list(
            "pk", "event__title", "event__makerspace_id", "member_id"
        ):
            labels[(Payment.SubjectType.EVENT_REGISTRATION, subject_id)] = (
                title,
                makerspace_id,
                member_id,
            )
    fixed_labels = {
        Payment.SubjectType.MAKERSPACE_MEMBERSHIP: "Membership dues",
        Payment.SubjectType.MEMBERSHIP_TERM: "Membership renewal",
        Payment.SubjectType.MEMBERSHIP_REQUEST: "Membership admission",
        Payment.SubjectType.MEMBERSHIP_TERM_START: "Membership term",
        Payment.SubjectType.GUEST_PASS: "Day pass",
        Payment.SubjectType.LOAN_DEPOSIT: "Loan deposit",
        Payment.SubjectType.LOAN_LATE_FEE: "Late return fee",
        Payment.SubjectType.LOAN_RENTAL: "Loan rental",
        Payment.SubjectType.LOAN_DAMAGE: "Damage charge",
        Payment.SubjectType.LOAN_LOST: "Lost item charge",
        Payment.SubjectType.MACHINE_SESSION: "Machine session",
        Payment.SubjectType.EVENT_ORDER: "Event tickets",
        Payment.SubjectType.EVENT_VENUE_FEE: "Venue fee",
        Payment.SubjectType.DONATION: "Donation",
        Payment.SubjectType.SPONSORSHIP: "Sponsorship",
        # Lane L21b (appended after L6).
        Payment.SubjectType.SUBMISSION_FEE: "Project entry fee",
        Payment.SubjectType.TEAM_REGISTRATION: "Team registration",
        Payment.SubjectType.EVENT_DEPOSIT: "Event deposit",  # hack-money G10
        Payment.SubjectType.SHOP_ORDER: "Shop order",
    }
    for payment in rows:
        label = fixed_labels.get(payment.subject_type)
        if label is None:
            continue
        labels[(payment.subject_type, payment.subject_id)] = (
            label,
            payment.makerspace_id,
            None,
        )
    return labels


def subject_label(payment, labels):
    if payment.subject_type == Payment.SubjectType.MEMBERSHIP_TERM:
        return render_renewal_snapshot(payment.subject_label)
    if payment.subject_label:
        return payment.subject_label
    resolved = labels.get((payment.subject_type, payment.subject_id))
    if resolved is not None:
        label, makerspace_id, member_id = resolved
        if (
            label
            and makerspace_id == payment.makerspace_id
            and (member_id is None or member_id == payment.member_id)
        ):
            return label
    return payment.get_subject_type_display() or "Payment"
