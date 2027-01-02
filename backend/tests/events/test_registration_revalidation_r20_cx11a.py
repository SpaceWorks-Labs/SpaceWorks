"""A completed transfer/switch change between preflight and canonical lock acquisition."""
from contextlib import contextmanager

import pytest
from django.utils import timezone
from rest_framework.exceptions import APIException

from apps.audit.models import AuditLog
from apps.events import attendance_confirmation as attendance, services_write_boundary as boundary, transfers
from apps.events.models import EventCommandReceipt, EventTicketTransfer, HackathonApplication
from apps.events.models_participation import EventAttendanceReply, EventParticipationSettings
from apps.events.orders_attendees import token_digest
from apps.events.programme_locks import event_scopes
from apps.hardware_requests.exceptions import workflow_exception_handler
from tests.events.orders_helpers import settings_for, ticketed_event, verified
from tests.events.checkin_helpers import register
from tests.modules.switch_matrix_object_helpers import response_pair
from tests.modules.test_switch_matrix_objects_ev_support import no_writes
from tests.modules.test_switch_matrix_objects_ev_world import domain_snapshot

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_events]


def retained():
    return (domain_snapshot(), list(EventAttendanceReply.objects.order_by("pk").values()),
            list(EventCommandReceipt.objects.order_by("pk").values()), list(AuditLog.objects.order_by("pk").values()))


@pytest.mark.parametrize("intervening", ["transfer", "disable"])
def test_attendance_revalidates_cached_registration_after_preflight(monkeypatch, intervening):
    space, event, _, _ = ticketed_event(amount=0)
    space.enabled_features = [*space.enabled_features, "events.attendance_confirmation"]
    space.save(update_fields=["enabled_features"])
    event.makerspace = space
    owner, recipient = verified("old-holder"), verified("new-holder")
    registration = register(event, owner)
    # The recipient is already in discovery: no scope-growth retry can mask this race.
    HackathonApplication.objects.create(event=event, member=recipient, state="draft")
    accounts = set(event_scopes(event_id=event.pk)[1])
    assert {owner.pk, recipient.pk} <= accounts
    settings_for(event, transfers_allowed=True)
    EventParticipationSettings.objects.create(event=event, makerspace=space, attendance_free_on_no=True)
    answer = EventAttendanceReply.objects.create(event=event, makerspace=space,
        registration=registration, asked_at=timezone.now())
    registration.event = event  # Deliberately cache the former holder's enabled configuration.
    token = "real-transfer-between-preflight-and-lock"
    transfer = EventTicketTransfer.objects.create(makerspace=space, registration=registration,
        from_member=owner, to_email=recipient.email, token_digest=token_digest(token), expires_at=event.starts_at)
    original = boundary.write_boundary
    changes = []

    @contextmanager
    def intervene(target, **kwargs):
        # Nested transfer calls use the actual boundary and commit before the old reply starts.
        monkeypatch.setattr(boundary, "write_boundary", original)
        if intervening == "transfer":
            moved = transfers.accept(token, user=recipient)
            assert (moved.member_id, moved.status) == (recipient.pk, "registered")
            assert recipient.pk in accounts
        else:
            live_space = type(space).objects.get(pk=space.pk)
            live_space.enabled_features.remove("events.attendance_confirmation")
            live_space.save(update_fields=["enabled_features"])
            assert "events.attendance_confirmation" in registration.event.makerspace.enabled_features
        before = retained()
        with no_writes():
            try:
                with original(target, **kwargs):
                    yield
            finally:
                # Decisions 517/520: the live repeat can refuse on boundary entry,
                # before preparation or __enter__ yields, and must preserve all rows.
                changes.append(retained() == before)

    monkeypatch.setattr(boundary, "write_boundary", intervene)
    with pytest.raises(APIException) as caught:
        attendance.reply(registration, actor=owner, answer="no", note="stale holder")
    response = workflow_exception_handler(caught.value, {})
    assert response_pair(response) == (404, "not_found")
    assert changes == [True]
    registration.refresh_from_db()
    assert registration.status == "registered" and registration.cancelled_at is None
    assert AuditLog.objects.filter(action="event.attendance.replied").count() == 0
    if intervening == "disable":
        answer.refresh_from_db()
        assert (answer.answer, answer.note, answer.replied_at, answer.effect) == ("", "", None, "none")
        space.save(update_fields=["enabled_features"])
        current = owner
    else:
        transfer.refresh_from_db()
        assert (transfer.status, transfer.accepted_by_id) == ("accepted", recipient.pk)
        assert registration.member_id == recipient.pk
        assert AuditLog.objects.filter(action="event.ticket_transferred", target_id=str(registration.pk)).count() == 1
        # The old holder's question went with them; staff ask the new holder.
        assert not EventAttendanceReply.objects.filter(registration=registration).exists()
        EventAttendanceReply.objects.create(event=event, makerspace=space, registration=registration,
                                            asked_at=timezone.now())
        current = recipient
    result = attendance.reply(registration, actor=current, answer="yes")
    assert (result.answer, result.effect, result.registration_id) == ("yes", "none", registration.pk)
    assert AuditLog.objects.filter(action="event.attendance.replied", target_id=str(registration.pk)).count() == 1
