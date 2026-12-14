"""Type changes conceal other people's and missing registrations across the events switch."""
import pytest
from django.urls import reverse

from apps.audit.models import AuditLog
from apps.events.models import EventTicketType
from tests.events.checkin_helpers import register
from tests.events.orders_helpers import l6_space, settings_for
from tests.events.ticketing_helpers import account, open_event
from tests.makerspaces.test_membership_switch_gaps_cx11a import member_client
from tests.modules.switch_gap_helpers_cx11a import restore
from tests.modules.switch_matrix_object_helpers import response_pair
from tests.modules.test_switch_matrix_objects_ev_support import disable, no_domain_writes
from tests.modules.test_switch_matrix_objects_ev_world import domain_snapshot

pytestmark = [pytest.mark.django_db, pytest.mark.area_events]


@pytest.mark.parametrize("native", [False, True], ids=["browser", "native"])
def test_type_change_resolves_owner_before_events_gate_and_restores_same_ticket(native):
    space = l6_space("type-change-standing")
    event = open_event(space)
    owner, outsider = account("type-owner"), account("type-outsider")
    registration = register(event, owner)
    settings_for(event, type_changes_allowed=True)
    ticket = EventTicketType.objects.create(event=event, makerspace=space, name="New free type", amount=0)
    client, foreign = member_client(owner, native), member_client(outsider, native)
    kwargs = {"makerspace_id": space.pk, "pk": registration.pk}
    url = reverse("member-ticket-change-type", kwargs=kwargs)
    missing_url = reverse("member-ticket-change-type", kwargs={**kwargs, "pk": 2147483647})
    body = {"ticket_type_id": ticket.pk}
    before = domain_snapshot()

    def concealed():
        with no_domain_writes():
            denied = foreign.post(url, body, format="json")
            assert response_pair(denied) == (404, "not_found")
            for probe in (client, foreign):
                missing = probe.post(missing_url, body, format="json")
                assert response_pair(missing) == (404, "not_found")
                assert missing.content == denied.content
        assert domain_snapshot() == before
        return denied.content

    original_body = concealed()
    switched = disable(space, "events")
    assert concealed() == original_body
    with no_domain_writes():
        denied = client.post(url, body, format="json")
    assert response_pair(denied) == (404, "module_disabled")
    assert denied.data["module"] == "events"
    assert domain_snapshot() == before
    restore(space, *switched)
    assert concealed() == original_body
    restored = client.post(url, body, format="json")
    assert response_pair(restored) == (200, None)
    assert restored.data == {"status": "changed", "registration_id": registration.pk,
                             "order": None, "checkout_url": ""}
    registration.refresh_from_db()
    assert (registration.member_id, registration.status, registration.ticket_type_id, registration.version) == (
        owner.pk, "registered", ticket.pk, 2)
    assert list(AuditLog.objects.filter(makerspace=space, actor=owner, action="event.ticket_type_changed").values_list(
        "target_id", "meta")) == [(str(registration.pk), {"registration_id": registration.pk,
        "from_ticket_type_id": None, "ticket_type_id": ticket.pk, "order_id": None,
        "before": None, "after": ticket.pk, "amount": "0.00", "difference": "0.00",
        "currency": "usd", "proposed": False})]
