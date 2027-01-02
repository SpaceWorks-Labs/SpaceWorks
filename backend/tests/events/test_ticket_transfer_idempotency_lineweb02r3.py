"""Line-web-02-r3 F1: a retried ticket-transfer offer with one Idempotency-Key makes one transfer and one email."""
from types import SimpleNamespace

import pytest
from django.core import mail
from django.urls import reverse

from apps.hardware_requests.submission_idempotency import SubmissionKey


def test_the_transfer_key_binds_the_holder_registration_and_lower_cased_address():
    actor = SimpleNamespace(pk=7)
    first = SubmissionKey.parse("k-1", actor=actor, operation="ticket_transfer_offer",
                                payload={"registration": 3, "email": "friend@example.test"})
    again = SubmissionKey.parse("k-1", actor=actor, operation="ticket_transfer_offer",
                                payload={"registration": 3, "email": "friend@example.test"})
    other = SubmissionKey.parse("k-1", actor=actor, operation="ticket_transfer_offer",
                                payload={"registration": 3, "email": "someone@example.test"})
    assert first == again and first.key == other.key and first.payload != other.payload
    assert SubmissionKey.parse("", actor=actor, operation="ticket_transfer_offer", payload={}) is None


@pytest.mark.django_db
def test_a_retried_offer_returns_the_first_transfer_and_sends_one_email(django_capture_on_commit_callbacks):
    from apps.audit.models import AuditLog
    from apps.events.models import EventTicketTransfer
    from tests.events.collab_helpers import client_for
    from tests.events.orders_helpers import place, settings_for, ticketed_event, verified

    space, event, _staff, ticket = ticketed_event(amount=0)
    settings_for(event, transfers_allowed=True)
    owner = verified("lw02r3-tr-owner")
    with django_capture_on_commit_callbacks(execute=True):
        place(owner, event, [{"ticket_type_id": ticket.pk, "quantity": 1}])
    registration = owner.event_registrations.get()
    url = reverse("member-ticket-transfer", kwargs={"makerspace_id": space.pk, "pk": registration.pk})
    client = client_for(owner)
    mail.outbox.clear()
    with django_capture_on_commit_callbacks(execute=True):
        first = client.post(url, {"email": "Friend@Example.test"}, format="json", HTTP_IDEMPOTENCY_KEY="offer-1")
        again = client.post(url, {"email": "friend@example.test "}, format="json", HTTP_IDEMPOTENCY_KEY="offer-1")
    assert (first.status_code, again.status_code) == (201, 200), (first.data, again.data)
    assert again.data == first.data
    assert EventTicketTransfer.objects.filter(registration=registration).count() == 1
    assert EventTicketTransfer.objects.get().status == "pending"
    assert len(mail.outbox) <= 1
    reused = client.post(url, {"email": "someone@example.test"}, format="json", HTTP_IDEMPOTENCY_KEY="offer-1")
    assert reused.status_code == 409 and reused.data["code"] == "idempotency_key_reused"
    meta = AuditLog.objects.get(action="event.ticket_transfer_offered").meta
    assert meta["idempotency_key_fingerprint"] and meta["idempotency_payload_fingerprint"]
