"""MEMBER-FINISH-A (decisions 1208, 1220): a failed channel delivery is retried by its own space's manager.

Live: the first retry at generation 0 enqueues the delivery exactly once and audits one `notification.delivery_requeued`
row; repeating the same click is acknowledged (200) but enqueues nothing more; the next generation retries again. The
closed refusals (skipped rows, another space's rows, switched-off channels) are pinned in `test_delivery_controls_f2`.
"""
import pytest

from apps.audit.models import AuditLog
from apps.integrations.models import NotificationDeliveryLog
from tests.return_helpers import authenticated_client, make_member, make_space

pytestmark = pytest.mark.django_db


@pytest.mark.allow_unadmitted_write(reason="The stand-in for the queue marks the row failed again.")
def test_a_manager_retries_a_failed_delivery_once_per_generation_and_a_repeated_click_enqueues_nothing(
        monkeypatch, django_capture_on_commit_callbacks):
    space = make_space("mfa-retry-live")
    actor = make_member("mfa-retry-manager", space)
    log = NotificationDeliveryLog.objects.create(makerspace=space, channel="slack", feature="bookings", event="confirmed",
                                                 text_body="Staff text", status="failed", error="notification_delivery_failed")
    calls = []

    def enqueue(pk):
        calls.append(pk)
        NotificationDeliveryLog.objects.filter(pk=pk).update(status="failed")

    monkeypatch.setattr("apps.integrations.dispatch_channels._enqueue_notification", enqueue)
    path = f"/api/v1/integrations/makerspace/{space.pk}/delivery-logs/channel/{log.pk}/retry"
    client = authenticated_client(actor)
    with django_capture_on_commit_callbacks(execute=True):
        assert client.post(path, {"generation": 0}, format="json").status_code == 200
    with django_capture_on_commit_callbacks(execute=True):
        assert client.post(path, {"generation": 0}, format="json").status_code == 200
    assert calls == [log.pk]
    assert AuditLog.objects.filter(actor=actor, action="notification.delivery_requeued").count() == 1
    log.refresh_from_db()
    assert log.retry_generation == 1
    with django_capture_on_commit_callbacks(execute=True):
        assert client.post(path, {"generation": 1}, format="json").status_code == 200
    assert calls == [log.pk, log.pk]
