"""What a kept payment was for, across a one-space restore (decision 2239).

A payment names its subject by ``subject_type`` and ``subject_id``, without a foreign key,
so nothing would report that one was split from the other. ``SUBJECT_RECORDS`` therefore
stay live like the payments they explain (``space_restore_money``), and leave only with an
event, membership or price that is itself newer than the backup. Every other subject rolls
back with the module it belongs to: it cannot be kept without the bookings, loans or
registrations around it. ``payments_without_subject`` names each payment that loses its
subject either way, with the person and the amount, before anybody confirms.
"""

from decimal import Decimal

from django.apps import apps
from django.utils.translation import gettext

from .space_restore_money import SUBJECT_RECORDS
from .space_restore_plan import KEPT_LIVE

# Payment.SubjectType value -> the record ``subject_id`` numbers.
SUBJECT_MODELS = {
    "machine_service_request": "machines.MachineServiceRequest",
    "machine_session": "machines.MachineSession",
    "booking": "bookings.Booking",
    "makerspace_membership": "makerspaces.MakerspaceMembership",
    "membership_term": "makerspaces.MembershipTerm",
    "membership_term_start": "makerspaces.MembershipTerm",
    "membership_request": "makerspaces.MembershipRequest",
    "guest_pass": "makerspaces.GuestPass",
    "loan_deposit": "hardware_requests.HardwareRequest",
    "loan_late_fee": "hardware_requests.HardwareRequest",
    "loan_rental": "hardware_requests.HardwareRequest",
    "loan_damage": "hardware_requests.RequesterAccountability",
    "loan_lost": "hardware_requests.RequesterAccountability",
    "event_registration": "events.EventRegistration",
    "event_deposit": "events.EventRegistration",
    "event_order": "events.EventOrder",
    "event_venue_fee": "events.EventVenueFee",
    "submission_fee": "events.HackathonSubmission",
    "team_registration": "events.HackathonTeam",
    "donation": "payments.Donation",
    "sponsorship": "payments.SponsorshipCharge",
    "shop_order": "shop.ShopOrder",
}
REMOVED, OLDER, REFUNDED = "removed", "older", "refunded"
LISTED = 200


def payments_without_subject(makerspace, archive, removed, explained=()):
    """Kept money whose subject goes (``removed``) or comes back as it was before the money moved (``older``),
    or comes back as paid although the money was given back since (``refunded``). A payment in
    ``explained`` is left out: its record comes back ended and is listed there.

    ``removed`` is ``GraphOutcome.deleted``: the rows of kept types that leave with a parent.
    """
    rows = [*_payments(makerspace, archive, removed, explained), *_prizes(removed), *_claims(makerspace, archive),
            *_repairs(makerspace, archive)]
    return {"rows": rows[:LISTED], "count": len(rows)}


def _payments(makerspace, archive, removed, explained=()):
    from apps.payments.models import Payment

    from .space_restore_refunds import money_back

    before = {int(row["pk"]): row["fields"] for row in archive.rows("payments.Payment")}
    refunded = money_back(makerspace.pk, archive)
    changed_types = _changed_ticket_types(makerspace, archive)
    for payment in Payment._base_manager.filter(makerspace_id=makerspace.pk).select_related("member").order_by("pk"):
        if payment.pk in explained:
            continue
        label = SUBJECT_MODELS[payment.subject_type]
        paid_since = before.get(payment.pk, {}).get("status") != payment.status
        if label in KEPT_LIVE:
            outcome = REMOVED if payment.subject_id in removed.get(label, ()) else None
            if outcome is None and label == "events.EventOrder" and payment.subject_id in changed_types:
                outcome = OLDER
        elif not (paid_since or payment.pk in refunded) or not archive.carries(label):
            outcome = None
        elif payment.subject_id in archive.pks(label):
            outcome = OLDER if paid_since else REFUNDED
        else:
            outcome = REMOVED if apps.get_model(label)._base_manager.filter(pk=payment.subject_id).exists() else None
        if outcome:
            yield _row(payment.get_subject_type_display(), payment.subject_label, payment.member, payment.amount,
                       payment.currency, outcome, payment.status)


def _changed_ticket_types(makerspace, archive):
    """Orders that changed the ticket type of a registration, which now shows the old type again."""
    from apps.events.models import EventOrder

    settled = {int(row["pk"]) for row in archive.rows("events.EventOrder") if row["fields"]["status"] == "paid"}
    return set(EventOrder._base_manager.filter(makerspace_id=makerspace.pk, kind="type_change", status="paid")
               .exclude(pk__in=settled).values_list("pk", flat=True))


def _prizes(removed):
    payouts = apps.get_model("events.HackathonPrizePayout")._base_manager.filter(
        pk__in=removed.get("events.HackathonPrizePayout", ())).select_related("prize", "recipient").order_by("pk")
    for payout in payouts:
        yield _row(payout._meta.verbose_name, payout.prize.name, payout.recipient, payout.amount, payout.currency,
                   REMOVED, payout.kind)


def _claims(makerspace, archive):
    """Travel claims decided since: what is owed stays, the claim itself rolls back."""
    from apps.payments.models import EventPayoutObligation
    from apps.payments.money import minor_unit_exponent

    claims = archive.rows("event_reimbursements.ReimbursementClaim")
    if not archive.carries("event_reimbursements.ReimbursementClaim"):
        return
    before = {str(row["fields"]["uuid"]) for row in claims}
    owed = EventPayoutObligation._base_manager.filter(makerspace_id=makerspace.pk).exclude(
        pk__in=archive.pks("payments.EventPayoutObligation")).select_related("owner_member").order_by("created_at")
    for item in owed:
        yield _row(item.get_source_kind_display(), item.event_title_snapshot, item.owner_member,
                   Decimal(item.approved_minor).scaleb(-minor_unit_exponent(item.currency)), item.currency,
                   OLDER if str(item.source_uuid) in before else REMOVED, item.state)


def _repairs(makerspace, archive):
    """Repairs paid for since: the expense stays in the ledger, the issue shows no payout again."""
    issues = apps.get_model("maintenance.IssueReport")
    if not archive.carries(issues._meta.label):
        return
    before = {int(row["pk"]): row["fields"].get("payout_entry") for row in archive.rows(issues._meta.label)}
    paid = issues._base_manager.filter(makerspace_id=makerspace.pk, payout_entry__isnull=False)
    for issue in paid.select_related("payout_entry").order_by("pk"):
        entry = issue.payout_entry
        if before.get(issue.pk) != entry.pk:
            yield _row(gettext("Paid repair"), issue.title, None, entry.amount, entry.currency,
                       OLDER if issue.pk in before else REMOVED, "")


def _row(kind, name, person, amount, currency, outcome, status):
    return {"kind": str(kind), "name": name, "person": (person.display_name or person.username) if person else "",
            "amount": str(amount), "currency": currency, "status": status, "outcome": outcome}


def reopen_cleared_seats(seats):
    """A paid place whose registration went can be filled again: by the order sweep for the buyer, by a new invite for others."""
    from apps.events.models import EventOrderSeat

    return EventOrderSeat._base_manager.filter(pk__in=seats, status="claimed", registration__isnull=True).update(
        status="unclaimed", claimed_at=None, seating_problem="", seating_checked_at=None)


__all__ = ("SUBJECT_MODELS", "SUBJECT_RECORDS", "payments_without_subject", "reopen_cleared_seats")
