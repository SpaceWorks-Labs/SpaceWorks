"""FIX-876: a worker whose delivery lease was taken over writes nothing and sends nothing."""
from datetime import timedelta
from unittest.mock import Mock

import pytest
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.integrations.delivery_lease import LeaseLost, lease_save
from apps.integrations.dispatch_channels_delivery import _deliver_notification
from apps.integrations.dispatch_delivery import _deliver
from apps.integrations.models import EmailLog, NotificationDeliveryLog
from apps.integrations.tasks import _claim_log, _claim_notification_log
from tests.return_helpers import make_space

pytestmark = [pytest.mark.django_db, pytest.mark.area_email, pytest.mark.area_notifications]


def _stale(model, pk):
    model.objects.filter(pk=pk).update(updated_at=timezone.now() - timedelta(hours=1))


@pytest.fixture
def space(settings, monkeypatch):
    settings.SPACEWORKS_DEPLOYMENT_PROFILE = "full"
    settings.EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"
    monkeypatch.setattr("apps.integrations.email.makerspace_mail_connection", lambda *_, **_more: (None, "s@example.test"))
    monkeypatch.setattr("apps.integrations.email.platform_mail_connection", lambda: (None, "s@example.test"))
    return make_space("fix876-lease")


@pytest.fixture
def email_log(space):
    return EmailLog.objects.create(makerspace=space, to_email="r@example.test", subject="hi",
                                   text_body="body", stream="account", event="optional_update")


@pytest.fixture
def channel_log(space, monkeypatch):
    monkeypatch.setattr("apps.integrations.dispatch_channels_delivery.channel_module_blocks", lambda *a: False)
    monkeypatch.setattr("apps.integrations.dispatch_channels.configuration_blocks", lambda *a: False)
    sent = Mock(return_value=True)
    monkeypatch.setattr("apps.integrations.telegram.send_message", sent)
    row = NotificationDeliveryLog.objects.create(makerspace=space, channel="telegram", feature="hardware_requests",
                                                 event="request.created", text_body="x")
    return row, sent


def test_claim_rotates_token_on_every_takeover(email_log):
    first = _claim_log(email_log.pk)
    assert first.lease_token and EmailLog.objects.get(pk=first.pk).lease_token == first.lease_token
    assert _claim_log(email_log.pk) is None  # still fresh: no takeover
    _stale(EmailLog, first.pk)
    second = _claim_log(email_log.pk)
    assert second.lease_token and second.lease_token != first.lease_token


def test_stale_email_worker_sends_and_writes_nothing_after_takeover(email_log, mailoutbox):
    stale = _claim_log(email_log.pk)
    _stale(EmailLog, stale.pk)
    holder = _claim_log(email_log.pk)
    audits = AuditLog.objects.count()
    before = EmailLog.objects.filter(pk=stale.pk).values().get()
    _deliver(stale)
    assert mailoutbox == []
    assert EmailLog.objects.filter(pk=stale.pk).values().get() == before
    assert AuditLog.objects.count() == audits
    _deliver(holder)
    assert len(mailoutbox) == 1
    row = EmailLog.objects.get(pk=stale.pk)
    assert (row.status, row.attempts) == ("sent", 1)


def test_stale_channel_worker_sends_and_writes_nothing_after_takeover(channel_log):
    row, sent = channel_log
    stale = _claim_notification_log(row.pk)
    _stale(NotificationDeliveryLog, row.pk)
    holder = _claim_notification_log(row.pk)
    assert holder.lease_token != stale.lease_token
    before = NotificationDeliveryLog.objects.filter(pk=row.pk).values().get()
    _deliver_notification(stale)
    sent.assert_not_called()
    assert NotificationDeliveryLog.objects.filter(pk=row.pk).values().get() == before
    _deliver_notification(holder)
    sent.assert_called_once()
    assert NotificationDeliveryLog.objects.get(pk=row.pk).status == "sent"


def test_holder_writes_succeed_and_stale_lease_save_raises(email_log):
    stale = _claim_log(email_log.pk)
    _stale(EmailLog, stale.pk)
    holder = _claim_log(email_log.pk)
    holder.error = "mine"
    lease_save(holder, ["error", "updated_at"])
    assert EmailLog.objects.get(pk=holder.pk).error == "mine"
    stale.error = "theirs"
    with pytest.raises(LeaseLost):
        lease_save(stale, ["error", "updated_at"])
    assert EmailLog.objects.get(pk=holder.pk).error == "mine"


def test_lease_lost_between_check_and_failure_write_records_nothing(email_log, monkeypatch):
    """Takeover while the provider call runs: the stale worker's terminal write is dropped."""
    stale = _claim_log(email_log.pk)

    def takeover_during_send(log, msg):
        EmailLog.objects.filter(pk=log.pk).update(lease_token="other", status="sending")
        raise OSError("boom")

    monkeypatch.setattr("apps.integrations.mail_providers.delivery.send", takeover_during_send)
    _deliver(stale)
    row = EmailLog.objects.get(pk=stale.pk)
    assert (row.lease_token, row.status, row.attempts, row.error) == ("other", "sending", 0, "")


def test_refresh_keeping_lease_does_not_let_a_stale_worker_adopt_the_new_token(email_log):
    from apps.integrations.delivery_lease import refresh_keeping_lease
    stale = _claim_log(email_log.pk)
    _stale(EmailLog, stale.pk)
    holder = _claim_log(email_log.pk)
    refresh_keeping_lease(stale)  # admit_held_email / readmit_platform_slot reload the worker's row
    assert stale.lease_token != holder.lease_token
    stale.error = "stale"
    with pytest.raises(LeaseLost):
        lease_save(stale, ["error", "updated_at"])
