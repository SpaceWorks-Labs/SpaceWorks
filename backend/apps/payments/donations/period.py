"""Month-end for gifts (persona-fx-shop-funds F14): a date range and how each was paid.

A gift belongs to the day it was received, or the day it was promised while not yet received,
on the space's own calendar.
"""

from django.db.models.functions import Coalesce
from django.utils.translation import gettext
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter
from rest_framework import serializers

from apps.makerspaces.local_time import local_day_bounds

PERIOD_PARAMETERS = tuple(
    OpenApiParameter(name, OpenApiTypes.DATE, required=False,
                     description=f"Gifts received {word} this day, in the space's time zone.")
    for name, word in (("from", "on or after"), ("to", "on or before")))


def period_bounds(space, params):
    """(start, end) instants of the asked range; either may be None. 400 on a bad date."""
    bounds = []
    for name, side in (("from", 0), ("to", 1)):
        text = params.get(name) or ""
        if not text:
            bounds.append(None)
            continue
        try:
            day = serializers.DateField().to_internal_value(text)
        except serializers.ValidationError as exc:
            raise serializers.ValidationError({name: exc.detail}) from None
        try:
            bounds.append(local_day_bounds(space, day)[side])
        except OverflowError:  # the first or last day a date can hold has no day beyond it
            raise serializers.ValidationError({name: [gettext("Choose a date nearer to today.")]}) from None
    return tuple(bounds)


def in_period(rows, space, params):
    start, end = period_bounds(space, params)
    if start is None and end is None:
        return rows
    rows = rows.annotate(counted_at=Coalesce("paid_at", "created_at"))
    if start is not None:
        rows = rows.filter(counted_at__gte=start)
    if end is not None:
        rows = rows.filter(counted_at__lt=end)
    return rows


def method_and_reference(payments):
    """{gift id: (method, reference)}: the effective offline receipt, else the online provider."""
    from apps.payments.models import ManualSettlement

    by_payment = {payment.pk: gift_id for gift_id, payment in payments.items()}
    found = {by_payment[pk]: (method, reference) for pk, method, reference in ManualSettlement.objects.filter(
        payment_id__in=list(by_payment), amended_by__isnull=True,
    ).values_list("payment_id", "method", "reference")}
    for gift_id, payment in payments.items():
        if gift_id not in found and payment.status == "paid_online":
            # Stripe keeps its own column; every other provider's payment id is the external one.
            found[gift_id] = (payment.provider,
                              payment.stripe_payment_intent_id or payment.external_payment_id or "")
    return found
