"""Staff quote a registration again after the space changed currency (decision 2268)."""

from decimal import Decimal

from django.utils.translation import gettext

from apps.audit import services as audit
from apps.events.exceptions import EventInvalidTransition
from apps.events.models import EventRegistration
from apps.payments.models import Payment

from .quote_currency import quote_outdated, space_currency
from .registration_locks import _lock_registration
from .services_write_boundary import event_write

_HOLDS_A_PLACE = (EventRegistration.Status.REGISTERED, EventRegistration.Status.ATTENDED)


@event_write(permission="manage_registrations")
def requote_registration(registration, *, actor, amount):
    """Freeze `amount` in the space's current currency; a confirmed place is then charged."""
    from .services_registration_state import _boundary

    services = _boundary()
    event = services._locked_event(registration.event_id, lock_makerspace=False)
    locked = _lock_registration(event, registration.pk)
    charged = Payment.objects.filter(
        makerspace=event.makerspace, subject_type=Payment.SubjectType.EVENT_REGISTRATION, subject_id=locked.pk)
    if (locked.status in (EventRegistration.Status.CANCELLED, EventRegistration.Status.REJECTED)
            or charged.exists() or not quote_outdated(locked)):
        raise EventInvalidTransition(gettext("This registration does not need a new quote."))
    previous = locked.quoted_currency
    locked.quoted_amount, locked.discount_amount = Decimal(amount), Decimal("0")
    locked.quoted_currency = space_currency(event.makerspace)
    locked.save(update_fields=["quoted_amount", "discount_amount", "quoted_currency"])
    audit.record(actor, "event.registration_requoted", makerspace=event.makerspace, target=locked,
                 meta={"currency_from": previous, "currency_to": locked.quoted_currency,
                       "amount": str(locked.quoted_amount)})
    if locked.status in _HOLDS_A_PLACE:
        from . import pay_window
        from .service_payments import create_for_registered_registration

        pay_window.open_for(locked, create_for_registered_registration(locked, actor), actor)
    return services._refresh(locked)
