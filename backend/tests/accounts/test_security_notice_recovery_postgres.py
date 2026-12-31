"""The sweep writes an interrupted security notice again, against the real tables (decision 2404)."""
from datetime import timedelta

import pytest
from django.core import mail
from django.test import override_settings
from django.utils import timezone

from apps.accounts import email_change_mail as change
from apps.accounts.models import User
from apps.accounts.security_alert_delivery import notice_source
from apps.integrations.models import EmailLog
from apps.integrations.stale_pending import recover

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
