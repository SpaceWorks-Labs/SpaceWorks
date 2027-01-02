"""UX-C: add-on and series-pass payloads carry the space's currency, so the client can format the price.
Also: the concealed-field NotFound answers the typed `not_found` code like every other 404."""

from decimal import Decimal

import pytest
from rest_framework import serializers
from rest_framework.test import APIRequestFactory

from apps.accounts.concealed_fields import ConcealedPrimaryKeyRelatedField
from apps.events.models import EventAddon, EventPassType
from apps.events.serializers_ticketing_staff import AddonSerializer, PassTypeStaffSerializer
from apps.events.views_ticketing_claims import PassTypeSerializer
from apps.hardware_requests.exceptions import workflow_exception_handler
from apps.payments.pricing.rates import RateCard
from tests.events.checkin_helpers import make_event
from tests.events.orders_helpers import l6_space, make_staff
from tests.events.test_series_passes import _series

pytestmark = pytest.mark.django_db


def test_addon_and_pass_payloads_carry_the_space_currency():
    space = l6_space("currency-uxd")
    staff = make_staff(space)
    expected = RateCard(space, "events").currency
    assert expected
    event = make_event(space)
    addon = EventAddon.objects.create(makerspace=space, event=event, name="Meal", amount=Decimal("5"))
    pass_type = EventPassType.objects.create(makerspace=space, series=_series(space, staff), name="Season",
                                             amount=Decimal("30"))
    assert AddonSerializer(addon).data["currency"] == expected
    assert PassTypeStaffSerializer(pass_type).data["currency"] == expected
    assert PassTypeSerializer(pass_type).data["currency"] == expected


def test_concealed_field_not_found_carries_the_typed_code():
    from apps.accounts.models import User

    class Body(serializers.Serializer):
        user = ConcealedPrimaryKeyRelatedField(queryset=User.objects.none())

    with pytest.raises(Exception) as caught:
        Body(data={"user": 999999}).is_valid(raise_exception=True)
    response = workflow_exception_handler(caught.value, {"request": APIRequestFactory().post("/x/"), "view": None})
    assert response.status_code == 404
    assert response.data["code"] == "not_found"
    assert "detail" in response.data
