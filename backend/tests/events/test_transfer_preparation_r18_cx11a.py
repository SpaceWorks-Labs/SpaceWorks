"""Recipient prerequisites precede custody at browser/native/service acceptance."""
from uuid import uuid4

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.events import transfers
from apps.events.models import EventTicketTransfer
from apps.events.orders_attendees import token_digest
from apps.presence.guard import MemberPresenceRequired
from tests.events.orders_helpers import settings_for
from tests.events.preparation_helpers_r18_cx11a import cold_event_world, block_all_preparation
from tests.events.test_preparation_refusals_r16_cx11a import retained, remove_only
from tests.events.test_submission_preparation_order_r15_cx11a import no_custody
from tests.modules.switch_matrix_object_helpers import response_pair
from tests.modules.test_switch_matrix_objects_ev_support import no_writes

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_events]


@pytest.mark.parametrize("entry", ["browser", "native", "service"])
@pytest.mark.parametrize("key", ["membership", "member_accounts"])
def test_transfer_acceptance_prerequisite_precedes_all_preparation(cold_event_world, monkeypatch, entry, key):
    space, event, _, registration, recipient, _, clients = cold_event_world
    settings_for(event, transfers_allowed=True)
    token = uuid4().hex
    transfer = EventTicketTransfer.objects.create(makerspace=space, registration=registration,
        from_member=registration.member, to_email=recipient.email, token_digest=token_digest(token),
        expires_at=event.starts_at)
    original_token, original_version = registration.checkin_token, registration.version

    def invoke():
        if entry == "service":
            return transfers.accept(token, user=recipient)
        return clients[entry == "native"].post(reverse("member-ticket-transfer-accept", kwargs={"token": token}))

    modules = remove_only(space, key)
    before = retained(space)
    with monkeypatch.context() as blocked:
        calls = block_all_preparation(blocked)
        with no_writes(http=entry != "service"):
            if entry == "service":
                with pytest.raises(MemberPresenceRequired) as caught:
                    invoke()
                # The canonical production handler supplies the same status/code as HTTP.
                from apps.hardware_requests.exceptions import workflow_exception_handler
                response = workflow_exception_handler(caught.value, {})
            else:
                response = invoke()
            assert response_pair(response) == (403, "membership_required")
        assert calls == []
        assert retained(space) == before
        no_custody(space)
    space.enabled_modules = modules
    space.save(update_fields=["enabled_modules"])
    result = invoke()
    if entry != "service":
        assert response_pair(result) == (201, None), result.data
    registration.refresh_from_db()
    transfer.refresh_from_db()
    assert (registration.member_id, registration.email, registration.status, registration.version) == (
        recipient.pk, recipient.email, "registered", original_version + 1)
    assert registration.checkin_token != original_token
    assert (transfer.status, transfer.accepted_by_id) == ("accepted", recipient.pk)
    assert transfer.decided_at is not None and transfer.decided_at <= timezone.now()
    assert AuditLog.objects.filter(makerspace=space, action="event.ticket_transferred",
                                   target_id=str(registration.pk)).count() == 1
