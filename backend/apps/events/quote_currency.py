"""A quoted price keeps the currency it was quoted in (decision 2268).

After a space changes currency, the frozen number is not charged as the same number in the new
one: nothing is charged until staff quote the registration again.
"""

from apps.audit import services as audit


def space_currency(makerspace):
    from apps.payments.models import MakerspacePaymentSettings

    return MakerspacePaymentSettings.for_makerspace(makerspace).default_currency


def quote_outdated(registration, current=None):
    """True when the frozen, non-zero quote is in a currency the space no longer uses."""
    if not registration.quoted_amount or registration.quoted_amount <= 0 or not registration.quoted_currency:
        return False
    return registration.quoted_currency != (current or space_currency(registration.event.makerspace))


def record_outdated(registration, actor):
    audit.record(actor, "event.registration_quote_outdated", makerspace=registration.event.makerspace,
                 target=registration, meta={"currency_from": registration.quoted_currency,
                                            "currency_to": space_currency(registration.event.makerspace)})
