from apps.core.lock_order import lock_makerspace
from apps.integrations.notification_cutover import guarded
import logging
from contextlib import ExitStack
from functools import partial

from django.db import transaction
from django.utils import timezone

from apps.integrations.models_push import PlatformPushSettings, PushDevice
from apps.integrations.push_fcm import PushProviderError, send_fcm
from apps.integrations.staff_notifications import staff_user_ids_for_feature
from apps.integrations.push_payload import push_data
from apps.integrations.models_tracking import PushDeliveryAttempt
from apps.notifications.member_push_leases import claim, complete
from apps.notifications.push_space import settle

logger = logging.getLogger(__name__)


@transaction.atomic
def _claim_staff_attempt(log, device):
    """(attempt, lease) with the space held once for both; no lease: another worker has it or it is done."""
    attempt = _reserve_staff_attempt(log, device)
    target = PushDeliveryAttempt.objects.filter(pk=attempt.pk, delivery_log_id=log.pk)
    return target, claim(target)


@transaction.atomic
def _reserve_staff_attempt(log, device):
    from apps.managed_hosting.platform_limits import channel_refusal
    space = lock_makerspace(log.makerspace_id, role="write", no_key=True)
    existing = PushDeliveryAttempt.objects.filter(delivery_log=log, push_device=device).first()
    if existing is not None:
        return existing
    refusal = channel_refusal(space, "native_push")
    return PushDeliveryAttempt.objects.create(
        delivery_log=log, push_device=device, recipient_id=device.user_id,
        platform=device.device_grant.registration.platform, provider_source="platform",
        status="skipped" if refusal else "pending",
        last_error="platform_credential_limit_reached" if refusal else "",
    )


@guarded(sending=True)
def send_device_push(settings_row, device, title, body, data, *, apns_client=None):
    """One provider call shared by staff fan-out and leased member delivery."""
    data = {key: str(value) for key, value in data.items()}
    if device.provider == PushDevice.Provider.FCM:
        if not settings_row.fcm_configured:
            return False
        send_fcm(settings_row, device.get_token(), title, body, data)
    elif device.provider == PushDevice.Provider.APNS:
        if not settings_row.apns_configured:
            return False
        from apps.integrations.push_apns import send_apns

        send_apns(settings_row, device.get_token(), device.environment, title, body, data, client=apns_client)
    else:
        return False
    return True


def deactivate_push_device(device):
    PushDevice.objects.filter(pk=device.pk, makerspace_id=device.makerspace_id).update(
        active=False, invalidated_at=timezone.now(),
    )


def _record_staff_attempt(device, target, lease, *, invalid_token=False, **result):
    """Runs with the space held (`push_space.settle`), after the provider answered."""
    changed = complete(target, lease, exhausted=invalid_token, **result)
    if changed and invalid_token:
        deactivate_push_device(device)
    return changed


def push_configured():
    try:
        row = PlatformPushSettings.load()
        return bool(
            (row.fcm_configured and row.get_fcm_service_account())
            or (row.apns_configured and row.get_apns_private_key())
        )
    except Exception:
        return False


@guarded(sending=True)
def deliver_native_push(log):
    # Additive master switch (plan A6): the platform credential check below still runs,
    # so enabling the feature on an unconfigured platform delivers nothing.
    from apps.makerspaces.platform import feature_enabled
    # Decision #86b: push keeps the mobile behaviour on every profile -- no free-profile
    # device or staff caps; only the shared bounded-runtime check applies per device.
    from .notification_cloud_fanout import check

    if log.makerspace_id and not feature_enabled(log.makerspace, "mobile.push"):
        return False
    from apps.managed_hosting.platform_switch import platform_allowed
    if log.makerspace_id and not platform_allowed(log.makerspace, "native_push"):
        return False  # decision 281: the Space Manager turned the platform push fallback off
    settings_row = PlatformPushSettings.load()
    if not (settings_row.fcm_configured or settings_row.apns_configured):
        return False
    from apps.integrations.destinations import NotificationScope

    user_ids = staff_user_ids_for_feature(
        log.makerspace,
        log.feature,
        event=log.event,
        scope=NotificationScope.from_dict((log.payload or {}).get("scope")),
    )
    from apps.notifications.preferences import personal_enabled
    user_ids = [uid for uid in user_ids if personal_enabled(
        log.makerspace, uid, log.feature, "native_push", event=log.event,
    )]
    devices = PushDevice.objects.filter(
        makerspace=log.makerspace, user_id__in=user_ids, active=True,
        device_grant__status="active", user__is_active=True, user__access_status="active",
        device_grant__registration__status="approved",
        device_grant__registration__makerspace__isnull=True,
    ).select_related("device_grant__registration")
    transient_failure = False
    from apps.integrations.push_apns import apns_client

    client = None
    with ExitStack() as clients:
        for device in devices:
            check()
            target, lease = _claim_staff_attempt(log, device)
            if lease is None:
                if target.exclude(status__in=("sent", "skipped")).exclude(last_error="invalid_token").exists():
                    transient_failure = True
                continue
            record = partial(_record_staff_attempt, device, target, lease)
            try:
                data = push_data(
                    event_id=(log.payload or {}).get("event_key") or str(log.pk),
                    makerspace_id=log.makerspace_id, feature=log.feature, event=log.event,
                    link=(log.payload or {}).get("link", ""),
                )
                provider_options = {}
                if device.provider == PushDevice.Provider.APNS and settings_row.apns_configured:
                    if client is None:
                        client = clients.enter_context(apns_client())
                    provider_options["apns_client"] = client
                sent = send_device_push(settings_row, device, log.makerspace.name[:64], log.text_body, data,
                                        **provider_options)
                check()
                settle(log.makerspace_id, partial(record, status="sent" if sent else "skipped",
                                                  error="" if sent else "provider_not_configured"))
            except PushProviderError as exc:
                changed = settle(log.makerspace_id, partial(
                    record, status="failed", invalid_token=exc.invalid_token,
                    error="invalid_token" if exc.invalid_token else "provider_failed"))
                if not (changed and exc.invalid_token):
                    transient_failure = True
                logger.warning("native_push_provider_failed", extra={
                    "push_device_id": device.pk, "provider": device.provider,
                    "invalid_token": exc.invalid_token,
                })
            except Exception:
                settle(log.makerspace_id, partial(record, status="failed", error="delivery_failed"))
                transient_failure = True
                logger.warning("native_push_delivery_failed", extra={
                    "push_device_id": device.pk, "provider": device.provider,
                })
    if transient_failure:
        raise PushProviderError("Native push delivery failed.")
    return True
