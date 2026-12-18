"""Edit and delete for ticket types and event categories, refusing changes history depends on.

A registration freezes its quote, but its `ticket_type` link is what reports, badges and the
check-in list read back. Deleting a used ticket type would silently null that link (SET_NULL)
and rewrite who bought what, so a referenced type can only be deactivated. Its price and
audience are likewise frozen once anybody registered with it. A category used by events is
refused for the same reason: SET_NULL would quietly uncategorise them.
"""

from django.utils.translation import gettext
from datetime import datetime
from decimal import Decimal
from django.db import transaction
from rest_framework.exceptions import APIException, ValidationError

from apps.audit.services import record
from apps.makerspaces.guards import require_module_locked

from .feature_gates import require_feature
from .capacity import CONFIRMED_STATUSES
from .models import Event, EventCategory, EventRegistration, EventTicketType
from .services_write_boundary import event_write

TICKET_FIELDS = ("name", "amount", "audience", "capacity", "sales_start_at", "sales_end_at", "is_active",
                 "tier_group", "tier_rank", "pricing_mode", "min_amount", "seats_per_ticket", "is_hidden",
                 "min_quantity", "per_order_limit")
FROZEN_WHEN_USED = ("amount", "audience", "pricing_mode", "seats_per_ticket")


def _audit_terms(ticket, fields):
    values = {}
    for field in fields:
        value = getattr(ticket, field)
        if isinstance(value, datetime):
            value = value.isoformat()
        elif isinstance(value, Decimal):
            value = str(value)
        values[field] = value
    return values


class ReferencedConflict(APIException):
    status_code = 409
    default_code = "referenced"

    def __init__(self, detail, code):
        super().__init__({"detail": detail, "code": code})


def _locked_ticket(ticket):
    from .services import _locked_event  # makerspace and series precede the event
    event = _locked_event(ticket.event_id)
    event.makerspace = require_module_locked(event.makerspace, "events")
    require_feature(event, "events.ticket_types")
    return event, EventTicketType.objects.select_for_update().get(pk=ticket.pk, event=event)


def update_ticket(ticket, *, actor, **values):
    """Public entry; the boundary needs the Event as its target, so the ticket rides as a keyword."""
    return _update_ticket(Event.objects.get(pk=ticket.event_id), ticket=ticket, actor=actor, values=values)


@event_write
def _update_ticket(event, *, ticket, actor, values):
    from .services import _validate
    from .programme_locks import lock_admission_sources
    # Promotion fences every participant; acquire the same complete account set `update_event` does.
    lock_admission_sources(event,
                           [*EventRegistration.objects.filter(event_id=ticket.event_id).values_list("member_id", flat=True),
                            getattr(actor, "pk", None)], include_authority=True)
    event, row = _locked_ticket(ticket)
    used = EventRegistration.objects.filter(ticket_type=row)
    from .models import EventOrderLine
    sold = used.exists() or EventOrderLine.objects.filter(ticket_type=row).exists()
    changed = sorted(field for field in TICKET_FIELDS if field in values and values[field] != getattr(row, field))
    if any(field in changed for field in FROZEN_WHEN_USED) and sold and not _price_drop(event, row, changed, values):
        raise ReferencedConflict(gettext("Price and audience are fixed once people registered with this ticket. "
                                 "Deactivate it and create a new ticket type instead."), "ticket_type_referenced")
    capacity = values.get("capacity", row.capacity)
    if "capacity" in changed and capacity:
        from .capacity import held_seats  # FLOW-EVENTS: sold-but-unclaimed and live-hold seats are owed too
        if capacity < used.filter(status__in=CONFIRMED_STATUSES).count() + held_seats(event, row):
            raise ValidationError({"capacity": gettext("Capacity cannot be lower than the registered and attended seats on this ticket.")})
    before = _audit_terms(row, changed)
    for field in changed:
        setattr(row, field, values[field])
    _validate(row)
    if row.sales_start_at and row.sales_end_at and row.sales_end_at <= row.sales_start_at:
        raise ValidationError({"sales_end_at": gettext("Sales end must be after sales start.")})
    if changed:
        row.save(update_fields=changed)
        record(actor, "event.ticket_updated", makerspace=event.makerspace, target=row,
               meta={"fields": changed, "before": before, "after": _audit_terms(row, changed)})
    if "amount" in changed:
        from apps.payments.price_drop.triggers import after_ticket_price
        after_ticket_price(actor, event, row)
    if {"capacity", "is_active"} & set(changed):
        _promote_waitlist(event, actor)
    return row


def _promote_waitlist(event, actor):
    """A capacity or activation change may free seats: promote the waitlist FIFO, as `update_event` does.

    Same gate and count as `update_event`; the per-registration check inside the promotion still
    refuses anyone whose own ticket (or the event) has no room, so other tickets stay untouched.
    """
    from .hackathons.admission_bridge import requires_admission
    from .services_core import _may_promote
    from .services_registration_state import promote_automatically
    from django.utils import timezone
    confirmed = EventRegistration.objects.filter(event=event, status__in=CONFIRMED_STATUSES).count()
    if (_may_promote(event, timezone.now()) and (event.capacity == 0 or event.capacity > confirmed)
            and (requires_admission(event.pk) or not event.registration_requires_approval)):
        promote_automatically(event, actor, None if event.capacity == 0 else event.capacity - confirmed)


def _price_drop(event, row, changed, values):
    """Lane L24 (#163A): with price-drop refunds on, a sold fixed-price ticket may get CHEAPER.

    Everything else stays frozen once sold; a rise is still refused, so nobody already
    holding the ticket can be asked for more, and the cheaper price opens refund cases.
    """
    from apps.makerspaces.platform import feature_enabled
    from apps.payments.price_drop import FEATURE
    frozen = [field for field in changed if field in FROZEN_WHEN_USED]
    return (frozen == ["amount"] and row.pricing_mode == "fixed" and values["amount"] < row.amount
            and feature_enabled(event.makerspace, FEATURE))


@transaction.atomic
def delete_ticket(ticket, *, actor):
    event, row = _locked_ticket(ticket)
    from .models import EventOrderLine
    if (EventRegistration.objects.filter(ticket_type=row).exists()
            or EventOrderLine.objects.filter(ticket_type=row).exists()):
        raise ReferencedConflict(gettext("Registrations or orders use this ticket type. Deactivate it instead of deleting it."),
                                 "ticket_type_referenced")
    record(actor, "event.ticket_deleted", makerspace=event.makerspace, target=row)
    row.delete()


def _locked_category(category):
    space = require_module_locked(category.makerspace_id, "events")
    return space, EventCategory.objects.select_for_update().get(pk=category.pk, makerspace=space)


@transaction.atomic
def update_category(category, *, actor, **values):
    space, row = _locked_category(category)
    changed = sorted(field for field in ("name", "slug") if field in values and values[field] != getattr(row, field))
    if "slug" in changed and EventCategory.objects.filter(makerspace=space, slug=values["slug"]).exclude(pk=row.pk).exists():
        raise ValidationError({"slug": gettext("Category already exists.")})
    for field in changed:
        setattr(row, field, values[field])
    if changed:
        row.save(update_fields=changed)
        record(actor, "event.category_updated", makerspace=space, target=row, meta={"fields": changed})
    return row


@transaction.atomic
def delete_category(category, *, actor):
    space, row = _locked_category(category)
    if row.events.exists():
        raise ReferencedConflict(gettext("Events use this category. Move them to another category first."),
                                 "category_referenced")
    record(actor, "event.category_deleted", makerspace=space, target=row)
    row.delete()
