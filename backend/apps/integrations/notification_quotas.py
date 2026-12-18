"""One quota reservation per delivery; tenant and recipient budgets commit together."""
from django.db import transaction

from apps.core.lock_order import lock_domain_parent
from django.utils import timezone

from .models_contract import NotificationDelivery
from .models_endpoints import ChannelConfiguration
from .reminder_routing import lock_delivery_envelopes


def reserve(delivery):
    from apps.makerspaces import limits
    with transaction.atomic():
        # Configuration precedes the envelope and delivery, matching destination callbacks.
        config = lock_domain_parent((delivery.makerspace_id,), ChannelConfiguration.objects.all(), role="write",
                                    strength="key_share").filter(channel=delivery.channel).first()
        lock_delivery_envelopes(NotificationDelivery.objects.filter(pk=delivery.pk, makerspace_id=delivery.makerspace_id))
        row = NotificationDelivery.objects.select_for_update().get(pk=delivery.pk)
        if row.quota_reserved_at:
            return True
        from apps.makerspaces.local_time import to_local
        day = to_local(delivery.makerspace, timezone.now()).date().isoformat()
        usage = (config.usage if config and config.usage.get("day") == day
            else {"day": day, "total": 0, "recipients": {}})
        key = str(delivery.envelope.recipient_id)
        personal = usage.get("recipients", {}).get(key, 0)
        if config and ((config.quotas.get("daily_limit") and usage["total"] >= config.quotas["daily_limit"])
                or (config.quotas.get("recipient_daily_limit") and personal >= config.quotas["recipient_daily_limit"])):
            from .operation_failure_policy import quota_warning
            quota_warning(delivery.makerspace, "integration." + row.channel, day, usage["total"], config.quotas.get("daily_limit"))
            quota_warning(delivery.makerspace, "integration." + row.channel + ".recipient", day, personal, config.quotas.get("recipient_daily_limit"))
            return False
        # Check both local limits BEFORE spending the deployment-wide reservation.
        if row.channel not in {"email", "in_app"} and not limits.reserve_notification_quota(delivery.makerspace, row.channel):
            return False
        if config and config.quotas:
            usage["total"] += 1
            usage["recipients"][key] = personal + 1
            config.usage = usage
            config.save(update_fields=["usage", "updated_at"])
            from .operation_failure_policy import quota_warning
            quota_warning(delivery.makerspace, "integration." + row.channel, day, usage["total"], config.quotas.get("daily_limit"))
            quota_warning(delivery.makerspace, "integration." + row.channel + ".recipient", day, personal + 1, config.quotas.get("recipient_daily_limit"))
        row.quota_reserved_at = timezone.now()
        row.save(update_fields=["quota_reserved_at", "updated_at"])
        delivery.quota_reserved_at = row.quota_reserved_at
        return True
