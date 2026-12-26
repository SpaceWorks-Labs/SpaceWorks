"""What members still have open in a space, so staff see it BEFORE they switch its area off (decision 2405).

Counts only, and read-only: switching off stays allowed. A kind whose app this deployment does not run counts 0.
"""
from django.utils import timezone
from django.utils.translation import ngettext
from rest_framework import serializers

from apps.hardware_requests.constants import ACTIVE_LOAN_STATUSES
from apps.separability.registry import runtime_active


class OpenWorkSerializer(serializers.Serializer):
    loans = serializers.IntegerField(help_text="Loans still out.")
    bookings = serializers.IntegerField(help_text="Members' bookings that have not ended.")
    event_places = serializers.IntegerField(help_text="Places (also pending or waitlisted) at events that have not ended.")
    machine_jobs = serializers.IntegerField(help_text="Machine jobs not yet collected or closed.")
    shop_orders = serializers.IntegerField(help_text="Shop orders not yet collected.")


def open_work(makerspace_id):
    now = timezone.now()
    counts = dict.fromkeys(("loans", "bookings", "event_places", "machine_jobs", "shop_orders"), 0)
    from apps.hardware_requests.models import HardwareRequest
    counts["loans"] = HardwareRequest.objects.filter(makerspace_id=makerspace_id, status__in=ACTIVE_LOAN_STATUSES).count()
    if runtime_active("bookings"):
        from apps.bookings.models import Booking
        counts["bookings"] = Booking.objects.filter(
            space__makerspace_id=makerspace_id, member__isnull=False, ends_at__gte=now,
            status__in=(Booking.Status.PENDING, Booking.Status.CONFIRMED),
        ).count()
    if runtime_active("events"):
        from apps.events.models import EventRegistration
        counts["event_places"] = EventRegistration.objects.filter(
            event__makerspace_id=makerspace_id, event__ends_at__gte=now,
            status__in=(EventRegistration.Status.PENDING_APPROVAL, EventRegistration.Status.REGISTERED,
                        EventRegistration.Status.WAITLISTED),
        ).exclude(event__status="cancelled").count()
    if runtime_active("machines"):
        from apps.machines.models import MachineServiceRequest
        status = MachineServiceRequest.Status
        counts["machine_jobs"] = MachineServiceRequest.objects.filter(
            makerspace_id=makerspace_id,
            status__in=(status.PENDING, status.CHANGES_REQUESTED, status.QUOTED, status.ACCEPTED,
                        status.IN_PROGRESS, status.COMPLETED),
        ).count()
    if runtime_active("shop"):
        from apps.shop.models import ShopOrder
        counts["shop_orders"] = ShopOrder.objects.filter(
            makerspace_id=makerspace_id,
            status__in=(ShopOrder.Status.AWAITING_PAYMENT, ShopOrder.Status.PAID, ShopOrder.Status.READY,
                        ShopOrder.Status.UNFULFILLED),
        ).count()
    return counts


def open_work_note(counts):
    """One plain line for the /control/ form; empty when nothing is open."""
    lines = []
    for key, one, many in (
        ("loans", "%d loan is still out.", "%d loans are still out."),
        ("bookings", "%d booking is still open.", "%d bookings are still open."),
        ("event_places", "%d event place is still open.", "%d event places are still open."),
        ("machine_jobs", "%d machine job is still waiting.", "%d machine jobs are still waiting."),
        ("shop_orders", "%d shop order is not collected.", "%d shop orders are not collected."),
    ):
        if counts[key]:
            lines.append(ngettext(one, many, counts[key]) % counts[key])
    return " ".join(lines)
