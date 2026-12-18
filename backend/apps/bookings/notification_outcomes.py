"""Decision 605(c): private reversals/resolutions; normal scans remain audit-only."""
from apps.accounts import rbac
from apps.accounts.models import User
from apps.integrations.notification_catalog_outcomes import render
from apps.integrations.notification_outbox import emit
from apps.integrations.notification_sources import NotificationSource, register_source
from apps.integrations.staff_notifications import staff_user_ids_for_feature
from apps.hardware_requests.notifications_p2 import safe_adapter
from . import booking_authority
from .models import Booking
from .models_departure import BookingIssue
from .notifications import grant_recipient_ids, requester_enabled

SOURCE = "bookings.outcome"


@safe_adapter
def notify(booking, event, fact):
    space = booking.space.makerspace
    recipients = {}
    if booking.member_id and requester_enabled(booking, event):
        recipients[booking.member_id] = "requester"
    for pk in staff_user_ids_for_feature(space, "bookings", event=event):
        if pk not in recipients:
            recipients[pk] = "staff"
    for pk in grant_recipient_ids(booking.space):
        if pk not in recipients:
            recipients[pk] = "member"
    for user in User.objects.filter(pk__in=recipients).order_by("pk"):
        audience = recipients[user.pk]
        if audience != "requester" and not booking_authority.can(user, booking.space, "manage_reservations"):
            continue
        emit(makerspace=space, recipient=user, feature="bookings", stream="bookings", event=event,
            audience=audience, source_kind=SOURCE, source_id=str(fact.pk),
            revision=str(booking.calendar_sequence), subject=booking,
            dedup_key=f"booking-outcome:{event}:{fact.pk}:{user.pk}", rendered={},
            context={"booking_id": booking.pk, "outcome": event, "makerspace.name": space.name})


def eligible(envelope):
    from apps.makerspaces.platform import module_enabled
    row = rbac.scope_notification_policy(Booking.objects.all(), makerspace_id=envelope.makerspace_id,
        field="space__makerspace_id").select_related("space__makerspace").filter(
        pk=envelope.context.get("booking_id"), calendar_sequence=envelope.revision).first()
    if not row or not module_enabled(row.space.makerspace, "bookings"):
        return False
    if envelope.event == "arrival_reversed":
        fact = row.check_in_events.order_by("-pk").first()
        valid = fact and str(fact.pk) == envelope.source_id and fact.action == "reversed" and row.arrived_at is None
    elif envelope.event == "issue_resolved":
        valid = rbac.scope_notification_policy(BookingIssue.objects.all(), makerspace_id=envelope.makerspace_id).filter(
            pk=envelope.source_id, booking=row, resolved_at__isnull=False).exists()
    else:
        return False
    if envelope.audience == "requester":
        return bool(valid and row.member_id == envelope.recipient_id and requester_enabled(row, envelope.event))
    return bool(valid and booking_authority.can(envelope.recipient, row.space, "manage_reservations"))


def register():
    register_source(SOURCE, NotificationSource(eligible, render))
