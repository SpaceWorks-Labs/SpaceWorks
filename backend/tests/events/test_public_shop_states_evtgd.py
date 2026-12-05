"""EVT-GAP-D: `public-event-ticket-shop` POST (access codes) is a READ over POST: it writes nothing in any event state.

Proof per state: a valid access code reveals the hidden ticket type on a live event (200), an invalid one answers
404 `access_code_invalid`, a cancelled or completed event is not in the public listing at all (404 `not_found`), and in every
case the whole domain row snapshot is unchanged and no order or payment exists. The route needs no role (public) and
resolves the event only inside the slug's own space, so another space's slug with this token is the same 404 as a missing token.
"""
from decimal import Decimal

import pytest
from django.urls import reverse
from rest_framework.test import APIClient

from apps.events.models import Event, EventOrder
from apps.events.promos import create_promo
from apps.events.ticketing import create_ticket
from apps.payments.models import Payment
from tests.events.orders_helpers import l6_space, ticketed_event
from tests.modules.switch_matrix_object_helpers import response_pair
from tests.modules.test_switch_matrix_objects_ev_world import domain_snapshot

pytestmark = pytest.mark.django_db


def _url(space, event):
    return reverse("public-event-ticket-shop", kwargs={"makerspace_slug": space.slug, "public_token": event.public_token})


@pytest.mark.parametrize("status", ["published", "cancelled", "completed"])
def test_shop_access_codes_write_nothing_in_any_event_state(status):
    space, event, staff, _general = ticketed_event(amount=10)
    secret = create_ticket(event, actor=staff, name="Crew", amount=Decimal(0), is_hidden=True)
    _promo, code = create_promo(event, actor=staff, kind="access", ticket_type_id=secret.pk, max_uses=5)
    Event.objects.filter(pk=event.pk).update(status=status)
    before = domain_snapshot()
    client = APIClient()
    bad = client.post(_url(space, event), {"access_codes": ["nope-nope-nope"]}, format="json")
    good = client.post(_url(space, event), {"access_codes": [code]}, format="json")
    if status == "published":
        assert response_pair(bad) == (404, "access_code_invalid"), bad.data
        assert response_pair(good) == (200, None), good.data
        assert secret.pk in [row["id"] for row in good.data["ticket_types"]]
    else:
        assert response_pair(bad) == (404, "not_found") and response_pair(good) == (404, "not_found")
    assert domain_snapshot() == before
    assert not EventOrder.objects.exists() and not Payment.objects.exists()


def test_another_spaces_slug_with_this_token_is_the_same_404_as_a_missing_token():
    space, event, _staff, _general = ticketed_event(amount=10)
    other = l6_space("evtgd-shop-other")
    client = APIClient()
    body = {"access_codes": ["nope-nope-nope"]}
    foreign = client.post(_url(other, event), body, format="json")
    missing = client.post(reverse("public-event-ticket-shop", kwargs={
        "makerspace_slug": other.slug, "public_token": "00000000-0000-0000-0000-000000000000"}), body, format="json")
    assert (foreign.status_code, foreign.data) == (missing.status_code, missing.data) and foreign.status_code == 404
