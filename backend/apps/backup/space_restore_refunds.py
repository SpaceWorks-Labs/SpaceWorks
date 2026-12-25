"""What a restore does with something whose money was given back, for every kind of charge.

Refunds stay live; most of what they were for rolls back. If the live record had ended (a
cancelled ticket, a revoked pass) and its money was given back, or a refund case still
waits for a decision, bringing it back valid would leave the person with both. So it comes
back ended, with the live end. A refund alone ends nothing: the preview then says that the
record comes back as paid although its money was returned.

``AFTER_REFUND`` decides every ``Payment.SubjectType``; a test refuses a new one without a
decision.
"""

from collections import defaultdict
from dataclasses import dataclass

from django.apps import apps

ENDS, GATED, NAMED, KEPT = "ends", "gated", "named", "kept"
# Payment.SubjectType value -> (what happens, why)
AFTER_REFUND = {
    "event_registration": (ENDS, "a refunded ticket must not open the door"),
    "event_deposit": (ENDS, "the deposit of a cancelled registration, which stays cancelled"),
    "event_order": (KEPT, "the order stays; its given-up seats keep their registrations cancelled"),
    "guest_pass": (ENDS, "a revoked day pass must not let anybody in"),
    "booking": (ENDS, "a cancelled booking must not hold the room again"),
    "makerspace_membership": (ENDS, "a revoked membership must not be active again"),
    "membership_term": (KEPT, "the term stays cancelled; a revoked membership stays revoked with it"),
    "membership_term_start": (KEPT, "the term stays cancelled; a revoked membership stays revoked with it"),
    "membership_request": (ENDS, "a paid application would admit the person again by itself"),
    "loan_deposit": (ENDS, "a closed loan could be picked up again without its deposit"),
    "loan_rental": (ENDS, "the same loan as its deposit"),
    "loan_late_fee": (ENDS, "the same loan as its deposit"),
    "loan_damage": (NAMED, "a fee for damage that happened; the fee gives no right to anything"),
    "loan_lost": (NAMED, "a fee for a loss that happened; the fee gives no right to anything"),
    "machine_service_request": (GATED, "machines.job_money_gate keeps a refunded prepaid job from running"),
    "machine_session": (NAMED, "charged after the machine was used; nothing is left to use"),
    "event_venue_fee": (NAMED, "charged to the organiser; a cancelled event stays cancelled with its refunds"),
    "submission_fee": (ENDS, "a withdrawn or disqualified project must not be judged again"),
    "team_registration": (GATED, "events team_payments holds the project, not the door: staff reject or charge the team again"),
    "donation": (KEPT, "the gift is itself a money record"),
    "sponsorship": (KEPT, "the agreement is itself a money record"),
    "shop_order": (KEPT, "the order is itself a money record"),
}


@dataclass(frozen=True)
class Ending:
    """``copied`` is the live end itself: who, when and why, never a value the space stores sealed.

    ``becomes`` names another end where the live one needs records the backup does not have.
    """

    opened: tuple
    ended: tuple
    copied: tuple
    person: str = ""
    named_by: str = ""
    state: str = "status"
    becomes: tuple = ()


ENDINGS = {
    "events.Event": Ending(("published",), ("cancelled",), ("version",), named_by="title"),
    "events.EventRegistration": Ending(
        ("pending_approval", "registered", "waitlisted"), ("cancelled", "rejected"),
        ("status_before_cancel", "cancelled_at", "version", "calendar_sequence", "calendar_updated_at"),
        "member", "event.title"),
    "makerspaces.GuestPass": Ending(
        ("issued", "active"), ("revoked",), ("revoked_by", "revoked_at", "revoked_reason"), "holder", "pass_date"),
    "bookings.Booking": Ending(
        ("pending", "confirmed"), ("cancelled", "rejected"),
        ("status_before_cancel", "cancelled_at", "decision_reason", "calendar_sequence", "calendar_updated_at"),
        "member", "space.name"),
    "makerspaces.MakerspaceMembership": Ending(
        ("active",), ("revoked",),
        ("revoked_at", "revoked_by", "revoked_actor_snapshot", "revocation_reason", "can_refer", "can_verify"), "user"),
    "makerspaces.MembershipRequest": Ending(
        ("requested", "invited", "awaiting_vouches", "awaiting_payment", "changes_requested",
         "accepted_awaiting_form", "held"), ("expired", "canceled", "revoked"), ("decided_at", "decided_by"),
        "user", state="state"),
    # Returned since: the backup knows no handover, and the return sweep would charge rent for one. "Expired"
    # would tell the borrower that they never came, so the loan comes back cancelled.
    "hardware_requests.HardwareRequest": Ending(
        ("accepted",), ("cancelled", "expired", "returned", "closed_with_issue"), ("closed_by", "closed_at"), "requester",
        becomes=(("returned", "cancelled"), ("closed_with_issue", "cancelled"))),
    "events.HackathonSubmission": Ending(
        ("draft", "submitted", "locked", "under_review", "judged"), ("withdrawn", "disqualified"), ("version",),
        named_by="title", state="state"),
}
# A subject ends together with this: the refunds of a cancelled event leave its registrations as they were.
ENDS_WITH = {
    "events.EventRegistration": ("events.Event", "event_id"),
    "events.EventOrder": ("events.Event", "event_id"),
    "events.EventVenueFee": ("events.Event", "event_id"),
    "events.HackathonTeam": ("events.Event", "event_id"),
    "events.HackathonSubmission": ("events.Event", "event_id"),
    "makerspaces.MembershipTerm": ("makerspaces.MakerspaceMembership", "membership_id"),
}
LOAN, USED_HOURS = "hardware_requests.HardwareRequest", "bookings.IncludedHoursUsage"
RETURNED_LOANS = "returned loans"  # beside the labels in ``StaleRows.changes``: loans closed by a return since the backup


def money_back(makerspace_id, archive=None):
    """Payments with a refund, or a refund case that may still become one; with ``archive``, only those new since."""
    from apps.payments.models import Refund, RefundCase

    refunds = Refund._base_manager.filter(payment__makerspace_id=makerspace_id, status__in=Refund.COUNTED_STATUSES,
                                          amended_by__isnull=True, amount__gt=0)
    cases = RefundCase._base_manager.filter(
        payment__makerspace_id=makerspace_id, status__in=(*RefundCase.ACTIVE_STATUSES, RefundCase.Status.APPROVED))
    if archive is not None:
        refunds = refunds.exclude(pk__in=archive.pks("payments.Refund"))
        cases = cases.exclude(pk__in=archive.pks("payments.RefundCase"))
    return {pk for rows in (refunds, cases) for pk in rows.values_list("payment_id", flat=True)}


def ended_since(makerspace, archive, found):
    """Add to ``found`` every archived record that must come back ended."""
    from apps.payments.models import Payment

    from .space_restore_subjects import SUBJECT_MODELS

    paid = Payment._base_manager.filter(makerspace_id=makerspace.pk, pk__in=money_back(makerspace.pk))
    asked = defaultdict(lambda: defaultdict(set))  # label -> pk -> payments
    for payment_id, kind, subject in paid.values_list("pk", "subject_type", "subject_id"):
        asked[SUBJECT_MODELS[kind]][subject].add(payment_id)
    for label, (parent, column) in ENDS_WITH.items():
        for pk, parent_pk in _live(label, asked[label]).values_list("pk", column) if asked[label] else ():
            if parent_pk:
                asked[parent][parent_pk] |= asked[label][pk]
    _memberships_of_applications(makerspace, asked)
    for label, ending in ENDINGS.items():
        if asked[label]:
            _end(archive, found, label, ending, asked[label])
    # An ended booking uses plan hours only if it still does live: an earlier restore of this
    # backup may have removed the row that gave them back.
    bookings = set(found.changes.get("bookings.Booking", ()))
    if bookings:
        used = list(apps.get_model(USED_HOURS)._base_manager.filter(booking_id__in=bookings).values_list(
            "pk", "booking_id", "entry", "reverses_id"))
        reversed_rows = {reverses for *_row, reverses in used}
        bookings -= {booking for pk, booking, entry, _reverses in used if entry == "consume" and pk not in reversed_rows}
        found.left_out[USED_HOURS] = {int(row["pk"]) for row in archive.rows(USED_HOURS)
                                      if int(row["fields"]["booking"]) in bookings}


def _live(label, pks):
    return apps.get_model(label)._base_manager.filter(pk__in=list(pks))


def _memberships_of_applications(makerspace, asked):
    applied = asked["makerspaces.MembershipRequest"]
    if not applied:
        return
    people = {user: pk for pk, user in _live("makerspaces.MembershipRequest", applied).values_list("pk", "user_id") if user}
    members = apps.get_model("makerspaces.MakerspaceMembership")._base_manager.filter(
        makerspace_id=makerspace.pk, track="community", user_id__in=list(people))
    for pk, user in members.values_list("pk", "user_id"):
        asked["makerspaces.MakerspaceMembership"][pk] |= applied[people[user]]


def _end(archive, found, label, ending, asked):
    archived = {int(row["pk"]): row["fields"] for row in archive.rows(label)
                if row["fields"][ending.state] in ending.opened and int(row["pk"]) in asked}
    if not archived:
        return
    meta = apps.get_model(label)._meta
    paths = [path for path in (ending.person, ending.named_by.rpartition(".")[0]) if path]
    rows = _live(label, archived)
    for live in (rows.select_related(*paths) if paths else rows).order_by("pk"):
        state = getattr(live, ending.state)
        if state not in ending.ended:
            if label != "makerspaces.MembershipRequest" or not _admission_over(live):
                continue
            state = "revoked"
        found.explained |= asked[live.pk]
        if live.pk in found.changes[label]:
            continue  # already ended by its order's seat
        if label == LOAN and state in dict(ending.becomes):
            found.changes[RETURNED_LOANS][live.pk] = {}
        found.changes[label][live.pk] = {
            ending.state: dict(ending.becomes).get(state, state),
            **{name: meta.get_field(name).value_from_object(live) for name in ending.copied}}
        person = getattr(live, ending.person) if ending.person else None
        name = live
        for part in ending.named_by.split(".") if ending.named_by else ():
            name = getattr(name, part)
        found.tickets_cancelled.append({
            "pk": live.pk, "kind": str(meta.verbose_name), "name": str(name) if ending.named_by else "",
            "person": (person.display_name or person.username) if person else ""})


def _admission_over(application):
    """The application was granted since, and what it granted has ended: paid, it would be granted again."""
    if application.state != "active":
        return False
    terms = apps.get_model("makerspaces.MembershipTerm")._base_manager.filter(admission_request_id=application.pk)
    if terms.exists():
        return not terms.filter(status="active").exists()
    members = apps.get_model("makerspaces.MakerspaceMembership")._base_manager.filter(
        makerspace_id=application.makerspace_id, user_id=application.user_id, track="community")
    return not members.filter(status="active").exists()


def release_ended_loans(changes, archive):
    """The backup's stock still holds the units of a loan that comes back closed: free them.

    The deposit of a returned loan was settled at the return. The pickup sweep would take the
    cancelled loan for an uncollected one and offer the part that was kept back as well.
    """
    from apps.audit import services as audit

    for loan in _live(LOAN, changes.get(RETURNED_LOANS, ())).select_related("makerspace").order_by("pk"):
        audit.record(None, "loan.charge_checked", makerspace=loan.makerspace, target=loan, meta={
            "request_id": loan.pk, "stage": "pickup_close", "subject_type": "loan_deposit",
            "deposit_release_assessed": True})
    if not changes.get(LOAN) or not archive.carries("inventory.InventoryProduct"):
        return 0  # the live stock stays, and it freed them already
    from apps.inventory.availability_shop_restore import release_closed_loans

    return release_closed_loans(sorted(changes[LOAN]))


__all__ = ("AFTER_REFUND", "ENDINGS", "ENDS_WITH", "ended_since", "money_back", "release_ended_loans")
