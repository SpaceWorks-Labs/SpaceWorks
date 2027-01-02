"""Channel-only purge preserves shared phone/alias protection and the other rail."""
from contextlib import contextmanager

from django.db import connection, transaction

from django.db.models import Q

from apps.integrations.models import (
    MakerspaceMessagingSettings, MessagingConsent, MessagingDelivery, MessagingWebhookEvent, WhatsAppTemplateBinding,
)
from apps.integrations.notification_cutover import guarded


@contextmanager
def consent_purge():
    """The existing immutable-history DELETE hatch, never an UPDATE permission."""
    with connection.cursor() as cursor:
        cursor.execute("SELECT current_setting('app.allow_immutable_delete', true)")
        previous = cursor.fetchone()[0] or ""
        cursor.execute("SELECT set_config('app.allow_immutable_delete', 'on', true)")
        try:
            yield
        finally:
            cursor.execute("SELECT set_config('app.allow_immutable_delete', %s, true)", [previous])


@guarded(mutation=True)
@transaction.atomic
def purge_channel(makerspace, channel):
    if channel not in {"sms", "whatsapp"}:
        raise ValueError("Unsupported addressed channel.")
    from apps.integrations.notification_privacy import lock_channel_purge_settings, prepare_channel_purge
    from apps.integrations.reminder_routing import lock_delivery_envelopes, preserve_whatsapp_settlement
    lock_channel_purge_settings(makerspace, channel)
    prepare_channel_purge(makerspace, channel)
    targets = channel_purge_targets(makerspace, channel)
    values = ({"sms_account_sid": "", "sms_auth_token": "", "sms_from_number": "", "sms_sender_key": None}
              if channel == "sms" else {"whatsapp_phone_number_id": "", "whatsapp_business_account_id": "",
              "whatsapp_access_token": "", "whatsapp_app_secret": "", "whatsapp_webhook_verify_token": "", "whatsapp_sender_key": None})
    MakerspaceMessagingSettings.objects.filter(makerspace=makerspace).update(**values)
    templates = targets.pop("template_bindings", None)
    if templates is not None:
        templates.delete()
    deliveries = targets["canonical_deliveries"]
    from apps.integrations.models_contract import NotificationDelivery
    # Configuration deletion also clears endpoint FKs on retained legs.
    affected = NotificationDelivery.objects.filter(makerspace=makerspace).filter(
        Q(channel=channel) | Q(endpoint__configuration__in=targets["channel_configurations"]))
    parent_ids = lock_delivery_envelopes(affected)
    affected_ids = list(affected.filter(envelope_id__in=parent_ids).order_by("pk")
                        .select_for_update(of=("self",)).values_list("pk", flat=True))
    legacy = targets["messaging_deliveries"]
    legacy_ids = list(legacy.order_by("pk").select_for_update(of=("self",)).values_list("pk", flat=True))
    targets["messaging_deliveries"] = legacy.filter(pk__in=legacy_ids)
    targets["canonical_deliveries"] = deliveries.filter(pk__in=affected_ids)
    preserve_whatsapp_settlement(targets["canonical_deliveries"])
    NotificationDelivery.objects.filter(pk__in=affected_ids,
        endpoint__configuration__in=targets["channel_configurations"]).exclude(channel=channel).update(endpoint=None)
    counts = {}
    with consent_purge():
        counts["messaging_consents"] = targets.pop("messaging_consents").delete()[0]
    for name, rows in targets.items():
        deleted, _ = rows.delete()
        if name in ("canonical_deliveries", "channel_configurations", "messaging_deliveries"):
            counts[name] = deleted
    return counts


def channel_purge_targets(makerspace, channel):
    from apps.integrations.models_contract import NotificationDelivery
    from apps.integrations.models_endpoints import ChannelConfiguration

    scope = {"makerspace": makerspace, "channel": channel}
    targets = {
        "messaging_consents": MessagingConsent.objects.filter(**scope),
        "canonical_deliveries": NotificationDelivery.objects.filter(**scope),
        "channel_configurations": ChannelConfiguration.objects.filter(**scope),
        "messaging_deliveries": MessagingDelivery.objects.filter(**scope),
        "webhook_events": MessagingWebhookEvent.objects.filter(**scope),
    }
    if channel == "whatsapp":
        targets["template_bindings"] = WhatsAppTemplateBinding.objects.filter(makerspace=makerspace)
    return targets


def sms_delete(makerspace, cursor):
    return purge_channel(makerspace, "sms")


def whatsapp_delete(makerspace, cursor):
    return purge_channel(makerspace, "whatsapp")


@guarded(mutation=True)
@transaction.atomic
def purge_user(user, makerspace_id):
    from apps.integrations.notification_privacy import scrub_account
    scrub_account(user, makerspace_id, purge_push=True)
    MessagingDelivery.objects.filter(user=user, makerspace_id=makerspace_id).delete()
    with consent_purge():
        MessagingConsent.objects.filter(user=user, makerspace_id=makerspace_id).delete()
    from apps.integrations.models_endpoints import NotificationEndpoint, NotificationEndpointChallenge
    NotificationEndpointChallenge.objects.filter(user=user, makerspace_id=makerspace_id).delete()
    NotificationEndpoint.objects.filter(user=user, makerspace_id=makerspace_id).delete()


@guarded(mutation=True)
@transaction.atomic
def archive_consents(user, spaces):
    from apps.core.lock_order import enter_pii_fence, lock_makerspaces
    from apps.audit.services import record
    from apps.integrations.models_contract import NotificationDelivery, NotificationEnvelope
    from .consent import live_consent
    from ..reminder_routing import lock_delivery_envelopes
    spaces = list(spaces)
    space_ids = tuple(space.pk for space in spaces)
    enter_pii_fence(space_ids)
    lock_makerspaces(space_ids, role="lock_only", for_pii=True)
    envelopes = NotificationEnvelope.objects.filter(recipient=user, makerspace_id__in=space_ids)
    parent_ids = lock_delivery_envelopes(envelopes=envelopes)
    list(NotificationDelivery.objects.filter(envelope_id__in=parent_ids, makerspace_id__in=space_ids)
        .order_by("pk").select_for_update().values_list("pk", flat=True))
    for space in spaces:
        for channel in ("sms", "whatsapp"):
            if live_consent(space, user, channel):
                row = MessagingConsent.objects.create(makerspace=space, user=user, channel=channel,
                    action="opted_out", source="account_archive", phone_e164=user.phone_e164 or "",
                    phone_verified_at=user.phone_verified_at)
                record(user, "messaging.consent_archived", makerspace=space, target=row, meta={"fields": ["action", "source"]})
        from apps.integrations.notification_privacy import scrub_account
        scrub_account(user, space.pk)
