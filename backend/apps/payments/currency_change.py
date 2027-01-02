"""A space currency change while prices are stored needs staff confirmation (decision 2198).

Stored prices carry no currency of their own, so changing the space currency reprices every one
of them without converting: 500 in one currency becomes 500 in another.
"""

from django.apps import apps
from django.db.models import Q
from django.utils.translation import gettext
from rest_framework.exceptions import APIException

from apps.audit import services as audit

CONFIRM_FIELD = "confirm_reprice"
CODE = "currency_change_confirmation_required"


def _priced(*fields):
    query = Q()
    for field in fields:
        query |= Q(**{f"{field}__gt": 0})
    return query


#: (kind, model, lookup naming the space, what counts as a stored price)
SOURCES = (
    ("default_prices", "payments.PricingDefaultLine", "default__makerspace_id", _priced("amount", "cap")),
    ("item_prices", "payments.PriceOverride", "makerspace_id", _priced("amount", "cap")),
    ("discounts", "payments.PriceDiscount", "makerspace_id", _priced("amount_off") & Q(is_active=True)),
    ("loan_charges", "payments.MakerspacePaymentSettings", "makerspace_id",
     _priced("loan_deposit_amount", "loan_late_fee_per_day", "loan_late_fee_cap")),
    ("item_deposits", "inventory.InventoryProduct", "makerspace_id", _priced("deposit_amount")),
    ("bookable_spaces", "bookings.BookableSpace", "makerspace_id", _priced("payment_amount")),
    ("machine_rates", "machines.MakerspaceMachineTypePricing", "makerspace_id", _priced("rate_per_unit", "flat_fee")),
    ("materials", "machines.MachineTypeConsumable", "makerspace_id", _priced("unit_price")),
    ("events", "events.Event", "makerspace_id", _priced("payment_amount")),
    ("event_series", "events.EventSeries", "makerspace_id", _priced("payment_amount")),
    ("ticket_types", "events.EventTicketType", "makerspace_id", _priced("amount", "min_amount")),
    ("pass_types", "events.EventPassType", "makerspace_id", _priced("amount", "occurrence_refund_amount")),
    ("event_addons", "events.EventAddon", "makerspace_id", _priced("amount")),
    ("promo_codes", "events.EventPromoCode", "makerspace_id", _priced("amount_off")),
    ("hackathon_fees", "events.HackathonProgrammeOptions", "event__makerspace_id",
     _priced("deposit_amount", "entry_fee", "team_fee")),
    ("event_booking_fees", "events.EventSalesSettings", "makerspace_id",
     _priced("booking_fee_fixed", "cancellation_fee")),
    ("venue_fees", "events.EventVenueFee", "makerspace_id",
     _priced("amount") & Q(mode="custom", status="configured")),  # a charged fee already carries its currency
    ("quote_thresholds", "machines.MakerspaceMachineTypePolicy", "makerspace_id", _priced("quote_above_amount")),
    ("prize_tax_threshold", "payments.EventMoneySettings", "makerspace_id",
     _priced("prize_tds_threshold") & Q(prize_tds_enabled=True)),
    # Every row starts with a minimum of 1 and no suggestions; only what staff changed counts.
    ("donation_amounts", "payments.DonationSettings", "makerspace_id",
     ~Q(minimum_amount=1) | ~Q(suggested_amounts=[])),
    # Frozen quotes are never charged as the new currency: these need quoting again.
    ("waiting_quotes", "events.EventRegistration", "event__makerspace_id",
     _priced("quoted_amount") & Q(status__in=("waitlisted", "pending_approval"))),
    ("prizes", "events.HackathonPrize", "event__makerspace_id", _priced("amount_per_winner", "estimated_value")),
    ("shop_variants", "shop.ShopVariant", "makerspace_id", _priced("price")),
    ("day_passes", "makerspaces.DayPassProduct", "makerspace_id", _priced("amount") & Q(currency="")),
    ("cancellation_fees", "payments.RefundPolicy", "makerspace_id", _priced("cancellation_fee")),
    ("membership_dues", "makerspaces.Makerspace", "pk", _priced("membership_dues_amount")),
    ("volunteer_credit", "makerspaces.CommunityPolicy", "makerspace_id", _priced("volunteer_credit_amount")),
)


class CurrencyChangeNeedsConfirmation(APIException):
    status_code = 409
    default_code = CODE


def stored_prices(makerspace_id):
    """What a currency change would reprice, as [{"kind", "count"}]."""
    found = []
    for kind, label, lookup, query in SOURCES:
        try:
            model = apps.get_model(label)
        except LookupError:  # a tombstoned app stores no prices
            continue
        count = model._default_manager.filter(query, **{lookup: makerspace_id}).count()
        if count:
            found.append({"kind": kind, "count": count})
    return found


def confirm_currency_change(actor, makerspace, before, after, confirmed):
    """Refuse an unconfirmed change, and audit a confirmed one. Caller holds the space lock."""
    if before == after:
        return
    affected = stored_prices(makerspace.pk)
    if not affected:
        return
    if not confirmed:
        raise CurrencyChangeNeedsConfirmation({
            "detail": gettext("Prices are stored in the current currency. Confirm that the amounts "
                              "stay the same in the new currency."),
            "code": CODE, "currency_from": before, "currency_to": after, "affected": affected,
        })
    audit.record(actor, "payment.currency_change_confirmed", makerspace=makerspace, target=makerspace, meta={
        "currency_from": before, "currency_to": after,
        "affected_count": sum(row["count"] for row in affected),
    })
