"""When a ticket may change hands or type: the switches, the state of the place, the cutoff and the approval rule."""
from datetime import timedelta

from django.utils import timezone
from django.utils.translation import gettext

from .models import EventRegistration
from .orders_errors import OrderRefused


def transfer_window_open(registration, settings_row, *, flag="transfers_allowed"):
    event = registration.event
    cutoff = event.starts_at - timedelta(hours=settings_row.transfer_cutoff_hours or 0)
    if flag == "transfers_allowed" and event.registration_requires_approval:
        return False
    return bool(getattr(settings_row, flag) and event.status == event.Status.PUBLISHED
                and registration.status == EventRegistration.Status.REGISTERED and timezone.now() < cutoff)


def require_transfers(registration, *, flag="transfers_allowed"):
    from .feature_gates import require_feature
    from .orders_quote import sales_settings
    require_feature(registration.event, "events.transfers")
    settings_row = sales_settings(registration.event)
    if flag == "transfers_allowed" and settings_row.transfers_allowed:
        require_no_approval(registration.event)
    if not transfer_window_open(registration, settings_row, flag=flag):
        raise OrderRefused("transfer_not_allowed", gettext("This ticket cannot be transferred or changed now."))


def require_no_approval(event):
    """Decision 2361: staff approved this person, not whoever the ticket would go to. Asked at the offer, when the
    link is opened and when it is accepted, so an offer older than the approval switch is refused too."""
    if event.registration_requires_approval:
        raise OrderRefused("transfer_not_allowed", gettext(
            "The organisers approve every guest of this event, so a ticket cannot be passed on. "
            "The place can be given back, or ask the organisers."), reason="approval_required")
