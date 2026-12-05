"""EVT-GAP-B2 (decision 1196): a CANCELLED event cannot sell.

Staff may still create ticket types, add-ons, promos and pass types on a cancelled event (the observed contract
pinned in test_states_money_evtgb.py), which is acceptable only because every way to BUY refuses it. This file is
that proof, exact status and code, for each purchase path: the ticket and add-on quote and order, the series pass,
the public shop, and the payment rails (hosted checkout and native mobile intent) of an order raised before the
event was cancelled. A refusal writes nothing.
"""
import pytest
from django.urls import reverse

from apps.events import services
from apps.events.addons import create_addon
from apps.events.models import Event, EventOrder, EventSeries
from apps.events.services_series_lifecycle import cancel_series
from apps.payments.models import Payment
from tests.events.collab_helpers import client_for
from tests.events.orders_helpers import place, quote, ticketed_event, verified
from tests.events.test_series_passes import _series
from tests.makerspaces.test_membership_switch_gaps_cx11a import member_client
from tests.modules.switch_matrix_object_helpers import response_pair

pytestmark = pytest.mark.django_db


def test_a_cancelled_event_takes_no_ticket_or_addon_quote_or_order():
    space, event, staff, ticket = ticketed_event(amount=12)
    addon = create_addon(event, actor=staff, name="Lunch", kind="meal", amount=5, stock=5)
    Event.objects.filter(pk=event.pk).update(status="cancelled")
    buyer = verified("buyer")
    bodies = ([{"ticket_type_id": ticket.pk, "quantity": 1}], {"addons": [{"addon_id": addon.pk, "quantity": 1}]})
    for response in (quote(buyer, event, bodies[0], **bodies[1]), place(buyer, event, bodies[0], **bodies[1]),
                     place(buyer, event, [], **bodies[1])):
        assert response_pair(response) == (404, "not_found"), response.data
    assert not EventOrder.objects.exists() and not Payment.objects.exists()


def test_a_cancelled_series_sells_no_pass():
    from decimal import Decimal
    from apps.events.models import EventPassType
    from tests.events.orders_helpers import l6_space, make_staff
    space = l6_space("evtb2-pass")
    staff = make_staff(space)
    series = _series(space, staff)
    pass_type = EventPassType.objects.create(makerspace=space, series=series, name="Season", amount=Decimal(30))
    cancel_series(series, actor=staff)
    assert EventSeries.objects.get(pk=series.pk).status == "cancelled"
    url = reverse("member-series-passes", kwargs={"makerspace_id": space.pk, "series_id": series.pk})
    response = client_for(verified("buyer")).post(url, {"pass_type_id": pass_type.pk}, format="json")
    assert response.status_code == 409 and response.data["code"] == "sold_out", response.data
    assert str(response.data["detail"]) == "There are no upcoming occurrences to cover."
    assert not EventOrder.objects.exists() and not Payment.objects.exists()


def test_the_public_shop_of_a_cancelled_event_is_not_found():
    space, event, _staff, _ticket = ticketed_event(amount=12)
    Event.objects.filter(pk=event.pk).update(status="cancelled", is_public=True)
    url = reverse("public-event-ticket-shop", kwargs={"makerspace_slug": space.slug, "public_token": event.public_token})
    response = client_for(verified("anon")).get(url)
    assert response_pair(response) == (404, "not_found"), response.data


def test_an_order_raised_before_the_cancel_cannot_be_paid_afterwards(django_capture_on_commit_callbacks):
    space, event, staff, ticket = ticketed_event(amount=12)
    buyer = verified("buyer")
    with django_capture_on_commit_callbacks(execute=True):
        placed = place(buyer, event, [{"ticket_type_id": ticket.pk, "quantity": 1}])
    assert placed.status_code == 201, placed.data
    payment = Payment.objects.get(subject_type="event_order")
    assert payment.status == "pending"
    with django_capture_on_commit_callbacks(execute=True):
        services.cancel(Event.objects.get(pk=event.pk), actor=staff)
    payment.refresh_from_db()
    assert payment.status == "canceled" and EventOrder.objects.get().status == "cancelled"  # the Payment enum spells it with one l
    url = reverse("member-payment-checkout", kwargs={"makerspace_id": space.pk, "payment_id": payment.pk})
    response = member_client(buyer, False).post(url, {}, format="json")
    assert response_pair(response) == (404, "not_found"), response.data
    # The native intent route is device-only (a browser session is 403 by design) and looks the payment up with this exact
    # queryset, `status=PENDING`: the cancelled payment is not found there either.
    from apps.payments.member_scope import member_payment_queryset
    assert not member_payment_queryset(buyer, space.pk).filter(pk=payment.pk, status=Payment.Status.PENDING).exists()
    assert member_payment_queryset(buyer, space.pk).filter(pk=payment.pk).exists()
