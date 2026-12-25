"""Decision 2355: a new deployment-wide or organization mail/message sender is told to the spaces it serves.

No personal-data window is asked (one belongs to a single space, and this belongs to none). Every write path
already audits; here the whole-space staff of each affected space get one notice per change, with no credential
in it. Watched on the models, so a new write path cannot miss it.
"""

import logging
from functools import partial

from django.db import transaction
from django.db.models.signals import post_save, pre_save
from django.utils.translation import gettext

logger = logging.getLogger(__name__)

#: model label -> (channel, fields whose change means messages now leave another way)
SENDERS = {
    "integrations.PlatformEmailSettings": ("email", (
        "email_provider", "email_provider_config", "smtp_host", "smtp_port", "smtp_username", "smtp_password",
        "from_email")),
    "integrations.PlatformSmsSettings": ("sms", (
        "is_enabled", "provider", "account_sid", "auth_token", "from_number", "notifications_enabled",
        "notifications_from_number")),
    "integrations.PlatformWhatsAppSettings": ("whatsapp", (
        "is_enabled", "app_id", "phone_number_id", "business_account_id", "access_token", "app_secret")),
    "integrations.PlatformPushSettings": ("push", (
        "fcm_service_account", "apns_private_key", "apns_team_id", "apns_key_id", "apns_topic")),
    "integrations.OrganizationEmailSender": ("organization_email", ("sender_name", "reply_to")),
}
SECRETS = frozenset({"email_provider_config", "smtp_password", "auth_token", "access_token", "app_secret",
                     "fcm_service_account", "apns_private_key"})


def _value(row, field):
    value = getattr(row, field, None)
    if field not in SECRETS or not value:
        return value
    from apps.makerspaces.secrets import decrypt_value
    try:
        return decrypt_value(value)  # a re-encrypted secret is not a changed one
    except Exception:
        return value


def changed(previous, row, fields):
    """Against a new row, a value counts only when it differs from the field's default."""
    before = previous if previous is not None else type(row)()
    return any(_value(before, field) != _value(row, field) for field in fields)


def affected_spaces(channel, row):
    """Open spaces only. A paused one is left out on purpose, whoever saves: nothing is sent from it meanwhile."""
    from apps.makerspaces.servability import request_scope, servable_queryset

    with request_scope():  # the superadmin who is saving must not widen this to paused spaces
        spaces = servable_queryset()
    if channel == "email":  # spaces with their own mail server or provider are not served by this one
        return spaces.filter(smtp_host="", email_provider="")
    if channel in ("sms", "whatsapp"):
        return spaces.exclude(makerspacemessagingsettings__use_platform_sender=False)
    if channel == "organization_email":
        return spaces.filter(events__organizers__organization_id=row.organization_id).distinct()
    return spaces


def tell_spaces(channel, row):
    from apps.notifications.models import Notification
    from config.locale_resolution import override_for

    from apps.tenant_migration.gate_runtime import fanout_tenant_write

    counts = {}
    for space in affected_spaces(channel, row).order_by("pk"):
        try:
            # A space frozen for a move is skipped, so no row lands outside its export.
            with fanout_tenant_write(space.pk, operation="sender_change_notice", counts=counts) as open_here:
                if not open_here:
                    continue
                with transaction.atomic(), override_for(makerspace=space):
                    Notification.objects.create(
                        makerspace=space, event="platform.sender_changed", level=Notification.Level.WARNING,
                        title=gettext("How messages are sent has changed"),
                        body=(gettext("A co-hosting organisation changed the sender of its event e-mail.")
                              if channel == "organization_email" else
                              gettext("The platform team changed the {channel} sender this space uses.").format(
                                  channel=channel)))
        except Exception:  # one failing space never stops the others
            logger.warning("sender_change_notice_failed", extra={"makerspace_id": space.pk, "channel": channel})


def _remember(sender, instance, raw=False, **kwargs):
    if raw:
        return
    channel, fields = SENDERS[sender._meta.label]
    previous = sender._default_manager.filter(pk=instance.pk).first() if instance.pk else None
    instance._sender_changed = changed(previous, instance, fields)


def _announce(sender, instance, raw=False, **kwargs):
    if raw or not instance.__dict__.pop("_sender_changed", False):
        return
    transaction.on_commit(partial(tell_spaces, SENDERS[sender._meta.label][0], instance))


def connect():
    from django.apps import apps

    for label in SENDERS:
        model = apps.get_model(label)
        pre_save.connect(_remember, sender=model, dispatch_uid=f"sender-change-before:{label}")
        post_save.connect(_announce, sender=model, dispatch_uid=f"sender-change-after:{label}")
