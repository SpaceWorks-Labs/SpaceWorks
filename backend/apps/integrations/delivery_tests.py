from django.db import transaction
from django.utils import timezone

from apps.integrations.dispatch_channels import _channel_configured, _enqueue_notification, configuration_blocks
from apps.integrations.models import NotificationDeliveryLog
from apps.makerspaces import limits


@transaction.atomic
def queue_destination_test(space, destination, text):
    blocked = configuration_blocks(space, destination.channel)
    configured = _channel_configured(space, destination.channel, destination)
    allowed = not blocked and configured and limits.reserve_notification_quota(space, destination.channel)
    error = ""
    if blocked:
        error = "notification_channel_configuration_disabled"
    elif not configured:
        error = "notification_channel_not_configured"
    elif not allowed:
        error = "notification_quota_exceeded"
    log = NotificationDeliveryLog.objects.create(
        makerspace=space, destination=destination, destination_label=destination.label,
        channel=destination.channel, feature="api_access", event="delivery_test", text_body=text,
        status="pending" if allowed else "failed",
        error=error, quota_reserved_at=timezone.now() if allowed else None,
    )
    if allowed:
        transaction.on_commit(lambda: _enqueue_notification(log.pk), robust=True)
    return log
