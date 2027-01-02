from types import SimpleNamespace
from unittest.mock import patch

from apps.events import programme_charges, registration_invites


def test_cancelled_event_attachment_uses_cancellation_in_both_mime_and_calendar():
    registration = SimpleNamespace(
        event=SimpleNamespace(status="cancelled", Status=SimpleNamespace(CANCELLED="cancelled")),
        event_id=4, status="registered",
    )
    envelope = SimpleNamespace(audience="requester", event="registration_updated")
    with (
        patch.object(registration_invites, "_registration", return_value=registration),
        patch.object(registration_invites, "invite_bytes", return_value=b"METHOD:CANCEL") as calendar,
        patch.object(registration_invites, "_tickets_on", return_value=True) as tickets,
    ):
        attachment, = registration_invites.attachments(envelope)

    calendar.assert_called_once_with(registration, cancel=True)
    assert attachment.mimetype == "text/calendar; charset=utf-8; method=CANCEL"
    tickets.assert_not_called()


def test_event_cancellation_closes_each_discovered_charge_generation():
    from apps.events.models import Event, EventRegistration, HackathonSubmission, HackathonTeam
    from apps.payments.models import Payment

    actor = object()
    event = SimpleNamespace(pk=4, makerspace=object())
    with (
        patch.object(EventRegistration.objects, "filter"),
        patch.object(HackathonSubmission.objects, "filter"),
        patch.object(HackathonTeam.objects, "filter"),
        patch.object(Event.objects, "select_related") as cancelled,
        patch.object(Payment.objects, "filter") as payments,
        patch.object(programme_charges.transaction, "on_commit", side_effect=lambda callback: callback()),
        patch.object(programme_charges, "close_charge") as close,
    ):
        cancelled.return_value.get.return_value = event
        payments.return_value.values_list.side_effect = [[], [(20, "team_registration", 3),
                                                               (21, "team_registration", 3)], []]
        programme_charges.close_for_cancelled_event(event, actor)

    assert [call.kwargs["payment_id"] for call in close.call_args_list] == [20, 21]
    assert {call.kwargs["subject_id"] for call in close.call_args_list} == {3}
