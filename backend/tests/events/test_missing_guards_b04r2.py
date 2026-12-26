"""B04-r2 F9: earlier fixes that had no test (B02-F4, B02-F8, B04-S2, B04-S3)."""
from decimal import Decimal

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from apps.events import id_cards
from apps.events.judging.prize_reads import prize_pool
from apps.events.models import Event
from apps.makerspaces.models import MakerspaceMembership
from apps.payments.donations.models_sponsors import Sponsor, SponsorshipCharge
from apps.payments.models import Payment, Refund
from apps.payments.services import create_payment
from tests.events.checkin_helpers import client_for
from tests.events.orders_helpers import order_url, ticketed_event, verified
from tests.events.test_card_routes_conditions_mod2b import register, world as card_world
from tests.events.test_machine_use_342 import world as machine_world

pytestmark = pytest.mark.django_db


def test_reconciling_more_cards_costs_no_more_queries():
    w = card_world("b04r2-reconcile")

    def queries():
        id_cards.reconcile_event(w.event.pk)  # issue what is missing first
        with CaptureQueriesContext(connection) as captured:
            assert id_cards.reconcile_event(w.event.pk) == (0, 0)
        return len(captured)

    register(w.space, w.event, "bea")
    two = queries()
    for number in range(18):
        register(w.space, w.event, f"more{number}")
    assert queries() == two


def test_a_refunded_sponsorship_leaves_the_prize_pool():
    space, event, _staff, _ticket = ticketed_event()
    staff = verified("b04r2-money")
    money = prize_pool(event)["currency"]
    sponsor = Sponsor.objects.create(makerspace=space, name="Sponsor", created_by=staff)
    charge = SponsorshipCharge.objects.create(makerspace=space, sponsor=sponsor, event=event, earmark="prize_pool",
                                              amount=Decimal("20"), currency=money, created_by=staff)
    payment = create_payment(makerspace=space, subject_type="sponsorship", subject_id=charge.pk, member=None,
                             amount=Decimal("20"), currency=money, created_by=staff)
    Payment.objects.filter(pk=payment.pk).update(status="paid_offline")
    assert prize_pool(event)["sponsor_funded"] == Decimal("20")
    Refund.objects.create(payment=payment, amount=Decimal("5"), currency=money, created_by=staff,
                          status=Refund.Status.SUCCEEDED, provider="stripe")
    assert prize_pool(event)["sponsor_funded"] == Decimal("15")


def test_a_revoked_member_gets_no_event_picker():
    w = machine_world("b04r2-revoked")
    MakerspaceMembership.objects.filter(makerspace=w.space, user=w.member).update(status="revoked")
    url = reverse("member-machine-use-events", kwargs={"makerspace_id": w.space.pk})
    assert client_for(w.member).get(url).status_code == 404


def test_an_offline_page_takes_no_order():
    _space, event, _staff, ticket = ticketed_event()
    Event.objects.filter(pk=event.pk).update(page_state=Event.PageState.OFFLINE)
    answer = client_for(verified("b04r2-buyer")).post(
        order_url(event), {"tickets": [{"ticket_type_id": ticket.pk, "quantity": 1}]}, format="json")
    assert answer.status_code == 404, answer.data
