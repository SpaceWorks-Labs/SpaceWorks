"""The recovery of waiting rows against the real claim and the real tables."""
from datetime import timedelta
from io import StringIO
from unittest.mock import patch

import pytest
from django.core import mail
from django.core.management import call_command
from django.test import override_settings
from django.utils import timezone

from apps.integrations.models import EmailLog, NotificationDeliveryLog
from apps.integrations.services import EmailRetryError, retry_email_log
from apps.integrations.stale_pending import NOT_SENT_IN_TIME, recover
from apps.integrations.tasks import _claim_log, _claim_notification_log
from tests.return_helpers import make_space

pytestmark = pytest.mark.django_db


def _aged(row, *, created=timedelta(hours=1), idle=timedelta(hours=1)):
    now = timezone.now()
    type(row).objects.filter(pk=row.pk).update(created_at=now - created, updated_at=now - idle)
    row.refresh_from_db()
    return row


def _mail(**values):
    return EmailLog.objects.create(**{"to_email": "a@example.com", "subject": "S", "text_body": "hello", **values})


def _flush():
    out = StringIO()
    call_command("flush_email_outbox", stdout=out)
    return out.getvalue().strip()


@override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
def test_a_waiting_mail_is_sent_once(django_capture_on_commit_callbacks):
    row = _aged(_mail())
    with django_capture_on_commit_callbacks(execute=True):
        assert _flush() == "retried 0, skipped 0, waiting: 1 sent, 0 closed"
    row.refresh_from_db()
    assert row.status == "sent" and len(mail.outbox) == 1
    with django_capture_on_commit_callbacks(execute=True):
        assert _flush() == "retried 0, skipped 0"
    assert len(mail.outbox) == 1


def test_a_code_and_an_old_mail_are_closed_and_stay_closed():
    code, old = _aged(_mail(text_body="")), _aged(_mail(), created=timedelta(days=90))
    assert recover() == {"sent": 0, "closed": 2, "refused": 0}
    for row in (code, old):
        row.refresh_from_db()
        assert (row.status, row.error) == ("failed", NOT_SENT_IN_TIME)
    assert _flush() == "retried 0, skipped 0"


def test_fresh_deferred_and_personal_rows_are_left_alone():
    rows = [_mail(), _aged(_mail(error="deferred:quiet_hours")), _aged(_mail(source_kind="notification.envelope"))]
    assert not any(recover().values())
    for row in rows:
        row.refresh_from_db()
        assert row.status == "pending"


def test_a_chat_row_is_queued_and_only_one_worker_claims_it(django_capture_on_commit_callbacks):
    space = make_space("stale-chat")
    row = _aged(NotificationDeliveryLog.objects.create(
        makerspace=space, channel="discord", feature="printing", event="failed", text_body="hello", lease_token="old"))
    with patch("apps.integrations.dispatch_channels._enqueue_notification") as queued, \
            django_capture_on_commit_callbacks(execute=True):
        assert recover()["sent"] == 1
    queued.assert_called_once_with(row.pk)
    row.refresh_from_db()
    assert row.lease_token != "old" and not any(recover().values())  # touched: not stale again at once
    assert _claim_notification_log(row.pk) is not None and _claim_notification_log(row.pk) is None


def test_a_person_may_repeat_a_stale_mail_but_not_a_fresh_one():
    with pytest.raises(EmailRetryError):
        retry_email_log(None, _mail())
    row = _aged(_mail(lease_token="old"))
    assert retry_email_log(None, row).lease_token != "old"
    assert _claim_log(row.pk) is not None and _claim_log(row.pk) is None


def test_an_inline_send_is_marked_before_the_provider_is_called():
    from apps.integrations.dispatch import _deliver

    row, seen = _mail(), []
    with patch("apps.integrations.mail_providers.delivery.send",
               side_effect=lambda log, msg: seen.append(EmailLog.objects.get(pk=row.pk).status)):
        _deliver(row)
    assert seen == ["sending"]
