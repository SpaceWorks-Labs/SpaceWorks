"""Provider delivery behind the stable non-email dispatch barrel."""
from apps.integrations.notification_cutover import guarded, sending_allowed

import logging
from django.utils import timezone
from apps.integrations.models import NotificationDeliveryStatus, NotificationDeliveryLog, NonEmailNotificationChannel
from .dispatch_channels import channel_module_blocks, sanitize_notification_error, _redact_exception_for_logging

from .delivery_lease import LeaseLost, assert_lease, lease_guarded, lease_save

logger = logging.getLogger(__name__)


def _destination_refusal(log):
    from .destinations import NotificationScope, _matches
    from .models_destinations import NotificationDestination
    from .notification_cloud_fanout import UnsupportedFanout
    from .notification_enums import ChatNotificationChannel

    rooms = NotificationDestination.objects.filter(makerspace_id=log.makerspace_id, channel=log.channel)
    if log.destination_id is None:
        if log.destination_label:
            return "notification_destination_deleted"
        # Configuring a room supersedes the old tenant-wide credential for this channel.
        if log.channel in ChatNotificationChannel.values and rooms.exists():
            return "notification_destination_out_of_scope"
        return ""
    destination = rooms.filter(pk=log.destination_id).first()
    if destination is None:
        return "notification_destination_unavailable"
    if not destination.is_active:
        return "notification_destination_inactive"
    try:
        matches = _matches(destination, NotificationScope.from_dict((log.payload or {}).get("scope")))
    except UnsupportedFanout:
        return "notification_destination_scope_unavailable"
    if not matches:
        return "notification_destination_out_of_scope"
    log.destination = destination
    return ""


@guarded()
@lease_guarded
def _deliver_notification(log) -> NotificationDeliveryLog:
    if not sending_allowed():
        return log
    from apps.operations.cloud_jobs.bounded import check
    check()
    if log.status in {NotificationDeliveryStatus.SENT, NotificationDeliveryStatus.SKIPPED}:
        return log
    if log.channel in {"sms", "whatsapp"} or log.channel not in NonEmailNotificationChannel.values:
        log.status, log.error = NotificationDeliveryStatus.SKIPPED, "personal_envelope_required"
        lease_save(log, ["status", "error", "updated_at"])
        return log

    # Re-checked here, not only at dispatch: a PENDING row can sit in the Celery queue
    # across a module uninstall, and a retry re-enters through this function. Without
    # this the toggle would be honoured for new alerts but not for queued ones.
    if channel_module_blocks(log.makerspace, log.channel):
        log.status = NotificationDeliveryStatus.SKIPPED
        log.error = "notification_channel_module_disabled"
        lease_save(log, ["status", "error", "updated_at"])
        return log

    from .dispatch_channels import configuration_blocks
    if configuration_blocks(log.makerspace, log.channel):
        log.status, log.error = NotificationDeliveryStatus.SKIPPED, "notification_channel_configuration_disabled"
        lease_save(log, ["status", "error", "updated_at"])
        return log

    refusal = _destination_refusal(log)
    if refusal:
        log.status, log.error = NotificationDeliveryStatus.SKIPPED, refusal
        lease_save(log, ["status", "error", "updated_at"])
        return log

    # Equipment room summaries re-check their live source, scope and room match on
    # every send, retry and release; other features' rows pass straight through.
    from apps.hardware_requests.notifications_p2_rooms import eligible_room
    if not eligible_room(log):
        log.status = NotificationDeliveryStatus.SKIPPED
        log.error = "equipment_source_no_longer_eligible"
        lease_save(log, ["status", "error", "updated_at"])
        return log

    from apps.integrations.timing_dispatch import defer_log
    if defer_log(log, kind='channel'):
        return log

    try:
        check()
        if log.status == NotificationDeliveryStatus.PENDING:  # an inline send has no claim: see stale_pending
            log.status = NotificationDeliveryStatus.SENDING
            lease_save(log, ["status", "updated_at"])
        assert_lease(log)  # holder check right before the outbound call; no DB lock is held
        if log.channel == NonEmailNotificationChannel.NATIVE_PUSH:
            from apps.integrations.push import deliver_native_push

            ok = deliver_native_push(log)
        elif log.channel == NonEmailNotificationChannel.TELEGRAM:
            from apps.integrations.telegram import send_message

            ok = send_message(
                log.makerspace,
                log.text_body,
                destination=log.destination,
            )
        elif log.channel == NonEmailNotificationChannel.WEBHOOK:
            from apps.integrations.webhooks import send_signed_webhook

            ok = send_signed_webhook(log)
        else:
            from apps.integrations.webhooks import send_webhook

            ok = send_webhook(
                log.makerspace,
                channel=log.channel,
                text=log.text_body,
                destination=log.destination,
            )
    except LeaseLost:
        raise
    except Exception as exc:
        log.status = NotificationDeliveryStatus.FAILED
        log.error = sanitize_notification_error(exc)
        _redact_exception_for_logging(exc)
        logger.exception(
            "notification_delivery_failed",
            extra={"notification_log_id": log.pk, "channel": log.channel},
        )
    else:
        if ok is True:
            log.status = NotificationDeliveryStatus.SENT
            log.error = ""
            log.sent_at = timezone.now()
        else:
            log.status = NotificationDeliveryStatus.FAILED
            log.error = "notification_channel_not_configured"
    finally:
        check()
        log.attempts += 1
        lease_save(log, ["status", "error", "attempts", "sent_at", "updated_at"])
    from .operation_failure_hooks import room
    room(log)
    return log
