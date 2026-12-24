"""Round 2 of line-spaces-03: the archived health filter (R2-F3) and at-most-once announcement mail (O5)."""

from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from django.utils import timezone

from apps.space_controls import announcements
from apps.space_controls.models import PlatformAnnouncement, PlatformAnnouncementEmailClaim as Claim

from .helpers import api, space, superadmin

pytestmark = pytest.mark.django_db
HEALTH = "/api/v1/admin/platform/space-health"
RECIPIENTS = {"1": "one@example.test", "2": "two@example.test"}


def test_suspended_space_with_an_archive_date_is_listed_under_both_filters():
    paused = space("paused-archived", lifecycle_state="suspended", archived_at=timezone.now())
    space("plain-active")
    client = api(superadmin())

    for wanted in ("archived", "suspended"):
        response = client.get(HEALTH, {"state": wanted})
        assert response.status_code == 200
        assert [row["id"] for row in response.data["results"]] == [paused.pk], wanted


def _announcement(now):
    return PlatformAnnouncement.objects.create(
        title="Maintenance", body="Tonight", send_email=True, starts_at=now - timedelta(minutes=1),
        created_by=superadmin("o5-root"))


def _dispatch(monkeypatch):
    dispatch = Mock(return_value=SimpleNamespace(status="sent"))
    monkeypatch.setattr("apps.integrations.dispatch.dispatch_email", dispatch)
    monkeypatch.setattr(announcements, "_recipients", lambda *_: dict(RECIPIENTS))
    return dispatch


def test_a_crash_after_sending_does_not_send_twice(monkeypatch):
    now = timezone.now()
    row = _announcement(now)
    dispatch = _dispatch(monkeypatch)
    record = announcements._record_deliveries
    monkeypatch.setattr(announcements, "_record_deliveries", Mock(side_effect=RuntimeError("worker died")))

    assert announcements.send_due_emails(now)["failed"]  # reported, and the other announcements still go out
    assert dispatch.call_count == 2

    monkeypatch.setattr(announcements, "_record_deliveries", record)
    announcements.send_due_emails(now + timedelta(minutes=5))
    announcements.send_due_emails(now + timedelta(minutes=10))

    assert dispatch.call_count == 2  # each manager got exactly one mail
    row.refresh_from_db()
    assert (row.email_recipient_count, row.email_pending) == (2, False)


def test_a_stuck_claim_is_sent_once_more_after_an_hour_and_then_given_up(monkeypatch):
    now = timezone.now()
    row = _announcement(now)
    dispatch = _dispatch(monkeypatch)
    # The worker claimed recipient 1 and died before recording whether the provider took it.
    Claim.objects.create(announcement=row, recipient_id=1, claimed_at=now)
    PlatformAnnouncement.objects.filter(pk=row.pk).update(email_pending=True, email_deliveries={"1": "claimed"})

    announcements.send_due_emails(now + timedelta(minutes=30))
    assert dispatch.call_count == 0  # still in flight: not resent within the hour

    announcements.send_due_emails(now + timedelta(minutes=61))
    assert [call.kwargs["to_email"] for call in dispatch.call_args_list] == ["one@example.test"]
    claim = Claim.objects.get(announcement=row, recipient_id=1)
    assert (claim.retried, claim.result) == (True, "sent")

    announcements.send_due_emails(now + timedelta(hours=3))
    assert dispatch.call_count == 1
    row.refresh_from_db()
    assert (row.email_recipient_count, row.email_pending) == (1, False)


def test_a_claim_still_stuck_after_its_retry_is_recorded_as_failed(monkeypatch):
    now = timezone.now()
    row = _announcement(now)
    dispatch = _dispatch(monkeypatch)
    Claim.objects.create(announcement=row, recipient_id=1, claimed_at=now - timedelta(hours=2), retried=True)
    PlatformAnnouncement.objects.filter(pk=row.pk).update(email_pending=True, email_deliveries={"1": "claimed"})

    announcements.send_due_emails(now)

    dispatch.assert_not_called()
    row.refresh_from_db()
    assert (row.email_failed_count, row.email_pending) == (1, False)
