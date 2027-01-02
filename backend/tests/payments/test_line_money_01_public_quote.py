import pytest
from rest_framework.test import APIClient

from apps.events.models import EventTicketType
from apps.machines.models import Machine, MachineConsumablePool
from tests.machines.test_member_machine_scope import make_type
from tests.payments.pricing.helpers import pricing_space, switch
from tests.payments.pricing.test_domain_seams import install
from tests.payments.pricing.test_quote_api import url
from tests.payments.test_track3_booking_event_charging import published_event


@pytest.mark.django_db
def test_public_quote_conceals_private_pools_and_respects_machine_affinity():
    space, _ = pricing_space("line-money-pool-quote")
    install(space, "machines")
    kind = make_type("line-money-quote-type", space)
    first = Machine.objects.create(makerspace=space, machine_type=kind, name="First", is_public=True)
    second = Machine.objects.create(makerspace=space, machine_type=kind, name="Second", is_public=True)
    hidden = Machine.objects.create(makerspace=space, machine_type=kind, name="Hidden", is_public=False)

    def pool(machine, *, is_public=True):
        return MachineConsumablePool.objects.create(
            makerspace=space, machine=machine, material="PLA", initial_grams=100,
            remaining_grams=100, is_public=is_public,
        )

    second_pool, private_pool, hidden_pool = pool(second), pool(first, is_public=False), pool(hidden)
    client = APIClient()

    def quote(pool_id, **target):
        return client.post(url(space), {"domain": "machines", "pool_id": pool_id, "quantity": "1", **target},
                           format="json")

    absent = quote(2_147_483_647, machine_id=first.pk)
    assert (absent.status_code, absent.json()["code"]) == (404, "not_found")
    for refusal in (quote(second_pool.pk, machine_id=first.pk), quote(private_pool.pk, machine_id=first.pk),
                    quote(hidden_pool.pk, machine_type_id=kind.pk), quote(private_pool.pk, machine_type_id=kind.pk)):
        assert (refusal.status_code, refusal.json()) == (404, absent.json())
    assert quote(second_pool.pk, machine_id=second.pk).status_code == 200
    assert quote(second_pool.pk, machine_type_id=kind.pk).status_code == 200


@pytest.mark.django_db
def test_public_quote_uses_the_events_ticket_visibility_rules():
    space, manager = pricing_space("line-money-ticket-quote")
    install(space, "events")
    switch(space, "events.ticket_types")
    event = published_event(space, manager)
    public = EventTicketType.objects.create(makerspace=space, event=event, name="Public", amount=10)
    hidden = EventTicketType.objects.create(makerspace=space, event=event, name="Hidden", amount=20, is_hidden=True)
    members = EventTicketType.objects.create(makerspace=space, event=event, name="Members", amount=30,
                                             audience=EventTicketType.Audience.MEMBER)
    client = APIClient()

    def quote(ticket_id):
        return client.post(url(space), {"domain": "events", "event_id": event.pk, "ticket_type_id": ticket_id},
                           format="json")

    absent = quote(2_147_483_647)
    assert (absent.status_code, absent.json()["code"]) == (404, "not_found")
    for ticket in (hidden, members):
        refused = quote(ticket.pk)
        assert (refused.status_code, refused.json()) == (404, absent.json())
    assert quote(public.pk).status_code == 200
