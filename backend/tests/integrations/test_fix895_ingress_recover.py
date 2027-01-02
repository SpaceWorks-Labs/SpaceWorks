"""FIX-895: ingress recovery's failure path must not overwrite a receipt a concurrent worker already processed."""
from datetime import timedelta

import pytest
from django.utils import timezone

from apps.integrations import notification_ingress
from apps.integrations.models_cutover import NotificationIngress


def _receipt(key, state="pending"):
    return NotificationIngress.objects.create(
        channel="sms", provider="twilio", transport="canonical", sender_key="+15550001111",
        dedupe_key=key, payload="x", state=state, next_attempt_at=timezone.now() - timedelta(minutes=1))


@pytest.mark.django_db
def test_failed_replay_does_not_demote_a_receipt_processed_meanwhile(monkeypatch):
    row = _receipt("fix895-processed")

    def worker_wins_then_fails(pk):
        # A concurrent worker commits `processed` between recover's read and this failure.
        NotificationIngress.objects.filter(pk=pk).update(state="processed", processed_at=timezone.now())
        raise RuntimeError("receipt_unavailable")

    monkeypatch.setattr(notification_ingress, "process", worker_wins_then_fails)
    notification_ingress.recover()
    row.refresh_from_db()
    assert row.state == "processed" and row.last_error == ""


@pytest.mark.django_db
def test_failed_replay_still_holds_a_receipt_that_is_not_processed(monkeypatch):
    row = _receipt("fix895-held")

    def fail(pk):
        raise RuntimeError("boom")

    monkeypatch.setattr(notification_ingress, "process", fail)
    notification_ingress.recover()
    row.refresh_from_db()
    assert row.state == "held" and row.last_error == "receipt_unavailable"
    assert row.next_attempt_at > timezone.now()
