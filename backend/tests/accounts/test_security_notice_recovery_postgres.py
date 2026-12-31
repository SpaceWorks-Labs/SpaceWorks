"""The sweep writes an interrupted security notice again, against the real tables (decision 2404)."""
from datetime import timedelta
from unittest.mock import patch

import pytest
from django.core import mail
from django.test import override_settings
from django.utils import timezone

from apps.accounts import email_change_mail as change, security_alerts
from apps.accounts.account_merge_mail import send_linked
from apps.accounts.account_purge_scrub import scrub_email_logs
from apps.accounts.address_ownership import OwnAddresses
from apps.accounts.models import SecurityAlert, User
from apps.accounts.security_alert_delivery import notice_source, prepare_notice
from apps.integrations.models import EmailLog
from apps.integrations.stale_pending import NOT_SENT_IN_TIME, recover
from apps.integrations.tasks_transient import deliver_transient_email_task

pytestmark = pytest.mark.django_db


def _interrupted(user, address):
    row = EmailLog.objects.create(to_email=address, subject="S", text_body="", stream="account",
                                  event="security_email_notice", audience="user", connection_kind="platform",
                                  **notice_source(user.pk, change.UNDONE))
    EmailLog.objects.filter(pk=row.pk).update(created_at=timezone.now() - timedelta(days=2),
                                             updated_at=timezone.now() - timedelta(days=2))
    return row


@override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
def test_the_old_address_still_hears_two_days_later(django_capture_on_commit_callbacks):
    user = User.objects.create_user(username="moved", email="now@example.test", password="x")
    true, over = _interrupted(user, "old@example.test"), _interrupted(user, "now@example.test")
    with django_capture_on_commit_callbacks(execute=True):
        assert recover()["sent"] == 2  # both are handed on; the source then refuses the one no longer true
    true.refresh_from_db()
    over.refresh_from_db()
    assert (true.status, true.text_body) == ("sent", "")
    assert (over.status, over.error) == ("skipped", "delivery_source_no_longer_eligible")
    assert [message.to for message in mail.outbox] == [["old@example.test"]]


@pytest.mark.parametrize("used,expired,true", [(False, False, True), (True, False, False), (False, True, False)],
                         ids=["open", "used", "expired"])
def test_a_deletion_notice_needs_the_open_link_it_points_at(used, expired, true):
    user = User.objects.create_user(username="leaving", email="now@example.test", password="x",
                                    deletion_requested_at=timezone.now())
    with patch.object(security_alerts, "enqueue"):
        alert = security_alerts.email_changed(user, "old@example.test")
    SecurityAlert.objects.filter(pk=alert.pk).update(
        used_at=timezone.now() if used else None,
        **({"sent_at": timezone.now() - timedelta(days=40), "expires_at": timezone.now() - timedelta(days=1)}
           if expired else {}))
    row = EmailLog(to_email="old@example.test", created_at=timezone.now(), **notice_source(user.pk, change.DELETION))
    assert prepare_notice(row) is true


def test_an_expired_queued_text_leaves_the_notice_waiting_for_the_sweep():
    user = User.objects.create_user(username="moved", email="now@example.test", password="x")
    row = _interrupted(user, "old@example.test")
    deliver_transient_email_task.apply(args=[row.pk, "no longer readable"])
    row.refresh_from_db()
    assert (row.status, row.error) == ("pending", "")


def test_a_notice_without_an_address_is_closed_as_failed():
    user = User.objects.create_user(username="moved", email="now@example.test", password="x")
    row = _interrupted(user, "")
    assert recover() == {"sent": 0, "closed": 1, "refused": 0}
    row.refresh_from_db()
    assert (row.status, row.error) == ("failed", NOT_SENT_IN_TIME)


@override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
def test_erasing_the_remaining_account_blanks_the_linked_row(django_capture_on_commit_callbacks):
    survivor = User.objects.create_user(username="kept", email="kept@example.test", password="x")
    with django_capture_on_commit_callbacks(execute=True):
        send_linked(["gone@example.test"], survivor)
    row = EmailLog.objects.get(event="account_merged")
    scrub_email_logs(survivor, None, OwnAddresses(survivor))
    row.refresh_from_db()
    assert (row.to_email, row.subject) == ("", "")
