from decimal import Decimal

import pytest
from django.urls import reverse
from rest_framework.exceptions import NotFound

from apps.events.promos import create_promo, redeem_promo
from apps.payments.models import MakerspacePaymentSettings
from tests.events.collab_helpers import client_for, make_staff
from tests.events.orders_helpers import ticketed_event
from tests.events.ticketing_helpers import event_space, open_event

pytestmark = pytest.mark.django_db


@pytest.mark.parametrize("currency, amount, accepted", [
    ("jpy", "100.50", False), ("jpy", "100", True), ("usd", "1.25", True), ("kwd", "1.251", True),
])
def test_fixed_promo_amount_respects_the_event_currency(currency, amount, accepted):
    space = event_space(f"fp-b-promo-{currency}")
    MakerspacePaymentSettings.objects.update_or_create(makerspace=space, defaults={"default_currency": currency})
    event = open_event(space)
    response = client_for(make_staff(space)).post(reverse("admin-event-promos", args=[event.pk]),
                                                   {"amount_off": amount}, format="json")
    if accepted:
        assert response.status_code == 201, response.data
        assert event.promo_codes.get(pk=response.data["id"]).amount_off == Decimal(amount)
    else:
        assert response.status_code == 400, response.data
        assert response.data["code"] == "invalid_amount_precision"
        assert response.data["field"] == "amount_off"
        assert not event.promo_codes.exists()


def test_ticket_specific_promo_cannot_be_spent_without_its_ticket_lines():
    _, event, actor, ticket = ticketed_event()
    promo, code = create_promo(event, actor=actor, percent_off=10, ticket_type_id=ticket.pk)
    with pytest.raises(NotFound) as refused:
        redeem_promo(event, code, Decimal("10"))
    assert refused.value.status_code == 404
    assert refused.value.detail["code"] == "promo_code_invalid"
    promo.refresh_from_db()
    assert promo.uses == 0
