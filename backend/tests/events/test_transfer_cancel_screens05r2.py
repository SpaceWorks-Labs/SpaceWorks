"""screens-05-r2 F3: the holder sees a waiting ticket offer and takes it back; the old link then says so."""
import secrets

import pytest
from django.urls import reverse
from rest_framework.test import APIClient

from apps.audit.models import AuditLog
from apps.events import services
from apps.events.models import EventOrderSeat, EventTicketTransfer
from apps.events.orders_attendees import token_digest
from apps.events.orders_errors import OrderRefused
from apps.events.transfers import find_offer
from apps.integrations.models import NotificationEnvelope
from tests.events.collab_helpers import client_for
from tests.events.orders_helpers import l6_space, settings_for, verified
from tests.events.test_transfers import _offer, _registered

pytestmark = [pytest.mark.django_db, pytest.mark.area_events]


@pytest.fixture
def offered(django_capture_on_commit_callbacks):
    """A waiting offer to `friend`, with a link token the test knows."""
    event, owner, registration = _registered(django_capture_on_commit_callbacks)
    settings_for(event, transfers_allowed=True)
    friend, token = verified("friend"), secrets.token_urlsafe(16)
    with django_capture_on_commit_callbacks(execute=True):
        assert _offer(owner, registration, friend.email).status_code == 201
    EventTicketTransfer.objects.update(token_digest=token_digest(token))
    kwargs = {"makerspace_id": event.makerspace_id, "pk": registration.pk}
    return {"event": event, "owner": owner, "friend": friend, "registration": registration, "token": token,
            "url": reverse("member-ticket-transfer", kwargs=kwargs),
            # The member page's own ticket; "member-event-registration-ticket" is the designed PDF/PNG, without offers.
            "ticket": reverse("member-event-ticket", kwargs=kwargs),
            "accept": reverse("member-ticket-transfer-accept", kwargs={"token": token})}


def test_the_ticket_shows_its_holder_the_waiting_offer(offered):
    owner = client_for(offered["owner"])
    offer = owner.get(offered["ticket"]).data["transfer_offer"]
    assert offer["to_email"] == offered["friend"].email and offer["expires_at"]
    assert client_for(offered["friend"]).get(offered["ticket"]).status_code == 404
    assert owner.delete(offered["url"]).status_code == 204
    assert owner.get(offered["ticket"]).data["transfer_offer"] is None


def test_a_cancelled_offer_cannot_be_accepted_and_says_so(offered):
    owner, friend = client_for(offered["owner"]), client_for(offered["friend"])
    assert owner.delete(offered["url"]).status_code == 204
    assert owner.delete(offered["url"]).status_code == 204  # repeating it is harmless
    transfer = EventTicketTransfer.objects.get()
    assert transfer.status == "cancelled" and transfer.decided_at
    for answer in (friend.get(offered["accept"]), friend.post(offered["accept"])):
        assert (answer.status_code, answer.data["code"], answer.data["reason"]) == (404, "claim_invalid", "cancelled")
    offered["registration"].refresh_from_db()
    assert offered["registration"].member == offered["owner"]
    logs = AuditLog.objects.filter(action="event.ticket_transfer_cancelled")
    assert [row.meta for row in logs] == [{"registration_id": offered["registration"].pk, "transfer_id": transfer.pk}]


def test_only_the_holder_cancels(offered):
    assert APIClient().delete(offered["url"]).status_code == 401
    for user in (offered["friend"], verified("stranger")):
        assert client_for(user).delete(offered["url"]).status_code == 404
    elsewhere = reverse("member-ticket-transfer", kwargs={
        "makerspace_id": l6_space("transfer-cancel-b").pk, "pk": offered["registration"].pk})
    assert client_for(offered["owner"]).delete(elsewhere).status_code == 404
    assert EventTicketTransfer.objects.get().status == "pending"


def test_cancelling_still_works_when_transfers_were_switched_off(offered):
    """Also on an event that no longer takes changes: it only stops the link."""
    settings_for(offered["event"], transfers_allowed=False)
    type(offered["event"]).objects.filter(pk=offered["event"].pk).update(status="completed")
    assert client_for(offered["owner"]).delete(offered["url"]).status_code == 204
    assert EventTicketTransfer.objects.get().status == "cancelled"


def test_after_an_accept_the_former_holder_cannot_cancel_and_was_told(offered, django_capture_on_commit_callbacks):
    with django_capture_on_commit_callbacks(execute=True):
        assert client_for(offered["friend"]).post(offered["accept"]).status_code == 201
    assert client_for(offered["owner"]).delete(offered["url"]).status_code == 404
    assert EventTicketTransfer.objects.get().status == "accepted"
    told = NotificationEnvelope.objects.get(event="ticket_transfer_accepted")
    assert told.recipient == offered["owner"]


def test_an_accept_that_read_the_offer_before_the_cancel_loses(offered, monkeypatch):
    """The link was looked up first; the cancel commits; the locked accept re-reads and refuses."""
    from apps.events import transfers

    waiting = transfers.find_offer(offered["token"])
    assert client_for(offered["owner"]).delete(offered["url"]).status_code == 204
    monkeypatch.setattr(transfers, "find_offer", lambda token: waiting)
    assert client_for(offered["friend"]).post(offered["accept"]).status_code == 404
    offered["registration"].refresh_from_db()
    assert offered["registration"].member == offered["owner"]


def test_an_old_link_stays_dead_when_the_holder_registers_again(offered, django_capture_on_commit_callbacks):
    """screens-05-r3 F1: a free place without an order keeps its row, so the old offer would fit again."""
    event, owner, friend = offered["event"], offered["owner"], client_for(offered["friend"])
    EventOrderSeat.objects.filter(registration=offered["registration"]).delete()  # the same row is only reused without a seat
    with django_capture_on_commit_callbacks(execute=True):
        services.cancel_registration(offered["registration"], actor=owner, member_cancel=True)
    assert EventTicketTransfer.objects.get().status == "cancelled"
    with django_capture_on_commit_callbacks(execute=True):
        again = services.register(event, member=owner, actor=owner,
                                  ticket_type_id=offered["registration"].ticket_type_id)
    assert (again.pk, again.status) == (offered["registration"].pk, "registered")
    refused = friend.post(offered["accept"])
    assert (refused.status_code, refused.data["code"], refused.data["reason"]) == (404, "claim_invalid", "cancelled")
    assert client_for(owner).get(offered["ticket"]).data["transfer_offer"] is None


def test_an_unknown_link_says_nothing_about_a_cancel():
    with pytest.raises(OrderRefused) as refused:
        find_offer("no-such-link")
    assert "reason" not in refused.value.detail
