import logging
import math

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from apps.core.lock_order import lock_makerspaces
from apps.makerspaces.constants import ACCOUNT_CODE_MAIL_SHARE_PERCENT

logger = logging.getLogger(__name__)


def _platform_limit_reached(makerspace, channel) -> bool:
    """Only the platform-credential path counts: native push always is; SMS/WhatsApp when the sender resolves
    to the platform row. Fail-open on any error (a limit check never drops a notification)."""
    try:
        from apps.managed_hosting.platform_limits import CHANNEL_KEYS, channel_refusal, platform_limit
        key = CHANNEL_KEYS.get(channel)
        if key is None or key == "platform_email_monthly" or platform_limit(makerspace, key) is None:
            return False
        if channel in ("sms", "whatsapp"):
            from apps.integrations.messaging.resolver import resolve_sender
            sender = resolve_sender(makerspace, channel)
            if sender is None or sender.provider_source != "platform":
                return False
        return channel_refusal(makerspace, channel, queued=channel in ("sms", "whatsapp", "native_push")) is not None
    except Exception:
        return False


def reserve_notification_quota(makerspace, channel) -> bool:
    from apps.makerspaces import limits

    if _platform_limit_reached(makerspace, channel):
        return False  # owner 2026-11-11: platform-credential allowance used up (every space; null = unlimited)
    try:
        from apps.managed_hosting.enforcement import monthly_refusal

        if channel in ("sms", "whatsapp") and monthly_refusal(makerspace, f"{channel}_monthly"):
            return False  # the plan's monthly allowance is used up
        # Inside the try: a malformed override makes the lookup itself raise, and that
        # must fail open like every other quota failure here rather than drop the fan-out.
        limit = limits.resource_limit(makerspace, channel)
        if limit is None:
            return True
        from apps.integrations.models import DailyNotificationCounter
        from apps.makerspaces.local_time import to_local

        with transaction.atomic():
            lock_makerspaces((makerspace.pk,), role="write")
            counter, _ = DailyNotificationCounter.objects.get_or_create(
                makerspace=makerspace, channel=channel, day=to_local(makerspace, timezone.now()).date()
            )
            counter = DailyNotificationCounter.objects.select_for_update().get(pk=counter.pk)
            if counter.count >= limit:
                from apps.integrations.operation_failure_policy import quota_warning
                quota_warning(makerspace, "daily." + channel, str(counter.day), counter.count, limit)
                return False
            counter.count += 1
            counter.save(update_fields=["count"])
            from apps.integrations.operation_failure_policy import quota_warning
            quota_warning(makerspace, "daily." + channel, str(counter.day), counter.count, limit)
            return True
    except Exception:
        details = {"makerspace_id": makerspace.pk, "channel": channel}
        logger.exception("notification_limit_check_failed", extra=details)
        return True


def reserve_platform_otp_quota(*, account_mail: bool = True) -> bool:
    """Reserve one globally capped platform OTP email in managed mode.

    ``account_mail=False`` is a code anyone can ask for without an account: it stops at the share kept for
    sign-up and recovery mail.
    """
    from apps.makerspaces import domain_verification

    if domain_verification.is_self_host():
        return True
    limit = settings.MANAGED_RESOURCE_LIMITS.get("otp_email")
    if limit is None:
        return True
    try:
        from apps.accounts.models import DailyOtpEmailCounter

        with transaction.atomic():
            counter, _ = DailyOtpEmailCounter.objects.get_or_create(
                day=timezone.now().date()
            )
            counter = DailyOtpEmailCounter.objects.select_for_update().get(pk=counter.pk)
            reserved = 0 if account_mail else math.ceil(limit * ACCOUNT_CODE_MAIL_SHARE_PERCENT / 100)
            if counter.count >= limit - reserved:
                return False
            counter.count += 1
            counter.save(update_fields=["count"])
            return True
    except Exception:
        logger.exception("platform_otp_limit_check_failed")
        return True


def reserve_platform_otp_sms_quota() -> bool:
    """Reserve one platform auth/OTP text against the daily cap.

    Unlike reserve_platform_otp_quota, this **also applies on self-host**, and that
    asymmetry is the point: an email OTP costs a self-hoster nothing, while every text
    is billed by their SMS vendor. A loop against the OTP endpoint would spend a real
    balance, so the cap protects the operator rather than the platform. It is a
    per-day ceiling on cost, not a fair-use limit.

    Managed mode may tighten it further via MANAGED_RESOURCE_LIMITS["otp_sms"].
    """
    from apps.makerspaces import domain_verification

    limit = getattr(settings, "OTP_SMS_DAILY_CAP", None)
    if not domain_verification.is_self_host():
        managed = settings.MANAGED_RESOURCE_LIMITS.get("otp_sms")
        if managed is not None:
            limit = managed if limit is None else min(limit, managed)
    if limit is None:
        return True
    try:
        from apps.integrations.models_sms import DailyOtpSmsCounter

        with transaction.atomic():
            counter, _ = DailyOtpSmsCounter.objects.get_or_create(
                day=timezone.now().date()
            )
            counter = DailyOtpSmsCounter.objects.select_for_update().get(pk=counter.pk)
            if counter.count >= limit:
                return False
            counter.count += 1
            counter.save(update_fields=["count"])
            return True
    except Exception:
        # Fail OPEN, matching its email twin: a broken counter must not lock every
        # member out of signing in. The cost ceiling is a guard, not a security
        # control -- the security controls are the cooldown and the attempt cap.
        logger.exception("platform_otp_sms_limit_check_failed")
        return True
