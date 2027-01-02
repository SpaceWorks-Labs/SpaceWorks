"""persona-fx-lending F9 (decision 2131): staff "Send reminder", the new-row ladder and a reminder line naming items."""
from datetime import timedelta
from zoneinfo import ZoneInfo

import pytest
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.hardware_requests import manual_reminders
from apps.hardware_requests.loan_reminders import reminder_line
from apps.hardware_requests.notifications import notify_return_due
from apps.integrations.models_contract import NotificationEnvelope
from apps.makerspaces.models_loan_policy import MakerspaceLoanPolicy
from tests.return_helpers import authenticated_client, make_issued_request, make_member, make_product, make_space

pytestmark = pytest.mark.django_db


def _overdue_loans(space, staff, count):
    loans = []
    for index in range(count):
        loan = make_issued_request(space, staff, [(make_product(space, name=f"Cordless drill {index}"), 1)])
        loan.return_due_at = timezone.now() - timedelta(days=2)
        loan.requester_contact_email = loan.requester.email  # somewhere the reminder can be received
        loan.save(update_fields=["return_due_at", "requester_contact_email"])
        loans.append(loan)
    return loans


def test_staff_remind_three_loans_once_per_day():
    space = make_space("remind-now")
    staff = make_member("remind-now-manager", space)
    loans = _overdue_loans(space, staff, 3)
    url = f"/api/v1/admin/makerspace/{space.pk}/requests/send-reminders"
    client = authenticated_client(staff)
    response = client.post(url, {"request_ids": [loan.pk for loan in loans]}, format="json")
    assert response.status_code == 200, response.data
    assert sorted(response.data["sent"] + response.data["waiting"] + response.data["not_sent"]) == sorted(
        loan.pk for loan in loans)
    assert AuditLog.objects.filter(action="request.return_reminder_attempted", actor=staff).count() == 3
    again = client.post(url, {"request_ids": [loans[0].pk]}, format="json")
    assert again.status_code == 409
    assert again.data["code"] == "reminder_recent"
    assert AuditLog.objects.filter(action="request.return_reminder_attempted", actor=staff).count() == 3


def test_a_foreign_loan_refuses_the_whole_call():
    space, other = make_space("remind-home"), make_space("remind-away")
    staff = make_member("remind-home-manager", space)
    own = _overdue_loans(space, staff, 1)[0]
    foreign = _overdue_loans(other, make_member("remind-away-manager", other), 1)[0]
    response = authenticated_client(staff).post(f"/api/v1/admin/makerspace/{space.pk}/requests/send-reminders",
                                                {"request_ids": [own.pk, foreign.pk]}, format="json")
    assert response.status_code == 404
    assert not AuditLog.objects.filter(action="request.return_reminder_attempted").exists()


def test_new_policy_rows_get_the_three_step_ladder():
    assert MakerspaceLoanPolicy.objects.create(makerspace=make_space("remind-ladder")).loan_reminder_offsets_hours == [-24, 0, 72]


def test_reminder_line_names_the_items():
    space = make_space("remind-line")
    loan = _overdue_loans(space, make_member("remind-line-manager", space), 1)[0]
    line = reminder_line(loan, timezone.now(), ZoneInfo("UTC"))
    assert "Cordless drill 0" in line
    assert "overdue" in line


def test_a_later_staff_reminder_is_a_new_send_even_though_the_loan_has_not_changed(monkeypatch):
    """B19 F1: the second send reused the first one's keys, queued nothing and still reported success."""
    space = make_space("remind-again")
    staff = make_member("remind-again-manager", space)
    loan = _overdue_loans(space, staff, 1)[0]
    url = f"/api/v1/admin/makerspace/{space.pk}/requests/send-reminders"
    client = authenticated_client(staff)
    mine = NotificationEnvelope.objects.filter(
        source_kind="hardware.request", source_id=str(loan.pk), event="return_reminder", audience="requester")

    assert client.post(url, {"request_ids": [loan.pk]}, format="json").data["waiting"] == [loan.pk]
    first = mine.count()
    assert first == 1
    # The scheduled path keeps its own keys: running it after a staff send adds exactly its one intent, once.
    notify_return_due(loan)
    notify_return_due(loan)
    assert mine.count() == first + 1

    monkeypatch.setattr(manual_reminders, "MANUAL_WINDOW", timedelta(0))  # the cooldown has passed
    assert client.post(url, {"request_ids": [loan.pk]}, format="json").data["waiting"] == [loan.pk]
    assert mine.count() == first + 2


def test_a_reminder_that_only_reaches_staff_is_not_reported_as_queued():
    """B19 F1: the audit row says queued only when something was queued for the borrower."""
    space = make_space("remind-nobody")
    staff = make_member("remind-nobody-manager", space)
    loan = _overdue_loans(space, staff, 1)[0]
    loan.anonymous_idempotency_key_fingerprint = "remind-nobody-marker"
    loan.requester_contact_email = ""  # nowhere to receive it: only staff get a copy
    loan.save(update_fields=["anonymous_idempotency_key_fingerprint", "requester_contact_email"])

    response = authenticated_client(staff).post(
        f"/api/v1/admin/makerspace/{space.pk}/requests/send-reminders", {"request_ids": [loan.pk]}, format="json")

    assert response.data == {"sent": [], "waiting": [], "not_sent": [loan.pk],
                             "reasons": {str(loan.pk): "no_contact"}}
    assert AuditLog.objects.get(action="request.return_reminder_attempted", actor=staff).meta["queued"] is False


def test_an_account_borrower_who_cannot_receive_anything_is_not_reported_as_reminded():
    """B19-r2 F2 and F3: an attempt that reaches nobody says so, and does not start the 24-hour wait."""
    space = make_space("remind-mute")
    staff = make_member("remind-mute-manager", space)
    loan = _overdue_loans(space, staff, 1)[0]
    url = f"/api/v1/admin/makerspace/{space.pk}/requests/send-reminders"
    client = authenticated_client(staff)

    address, loan.requester_contact_email = loan.requester_contact_email, ""
    loan.save(update_fields=["requester_contact_email"])
    first = client.post(url, {"request_ids": [loan.pk]}, format="json")

    assert (first.data["sent"], first.data["waiting"], first.data["not_sent"]) == ([], [], [loan.pk])
    assert first.data["reasons"] == {str(loan.pk): "cannot_receive"}
    assert AuditLog.objects.get(action="request.return_reminder_attempted", actor=staff).meta["queued"] is False

    loan.requester_contact_email = address
    loan.save(update_fields=["requester_contact_email"])
    again = client.post(url, {"request_ids": [loan.pk]}, format="json")  # the channel is back

    assert again.status_code == 200, again.data
    assert again.data["waiting"] == [loan.pk]
