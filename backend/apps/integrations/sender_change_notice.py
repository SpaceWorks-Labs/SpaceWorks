"""Decision 2355: a new deployment-wide or organization mail/message sender is told to the spaces it serves.

No personal-data window is asked (one belongs to a single space, and this belongs to none). Every write path
already audits; here the whole-space staff of each affected space get one notice per change, with no credential
in it. Watched on the models, so a new write path cannot miss it. ``tell_spaces`` also carries the payment
account notices (decision 2369).
"""

import logging
from functools import partial

from django.db import transaction
from django.db.models.signals import post_save, pre_delete, pre_save
from django.utils.translation import gettext

logger = logging.getLogger(__name__)

ORGANIZATION_FEATURE = "events.organization_sender"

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
                     "fcm_service_account", "apns_private_key", "stripe_secret_key", "stripe_webhook_secret",
                     "razorpay_key_secret", "razorpay_webhook_secret"})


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


def open_spaces():
    """Open spaces only. A paused one is left out on purpose, whoever saves: nothing is sent from it meanwhile."""
    from apps.makerspaces.servability import request_scope, servable_queryset

    with request_scope():  # the superadmin who is saving must not widen this to paused spaces
        return servable_queryset()


def affected_spaces(channel, row):
    spaces = open_spaces()
    if channel == "email":  # spaces with their own mail server or provider are not served by this one
        return spaces.filter(smtp_host="", email_provider="")
    if channel in ("sms", "whatsapp"):
        return spaces.exclude(makerspacemessagingsettings__use_platform_sender=False)
    if channel == "organization_email":
        return spaces.filter(events__organizers__organization_id=row.organization_id).distinct()
    return spaces


def _sender_message(channel):
    body = (gettext("A co-hosting organisation changed the sender of its event e-mail.")
            if channel == "organization_email" else
            gettext("The platform team changed the {channel} sender this space uses.").format(channel=channel))
    return gettext("How messages are sent has changed"), body


def tell_spaces(channel, row, *, spaces=None, event="platform.sender_changed", message=None,
                required=False):
    """One notice each. ``message`` returns (title, body) and is called in the space's language."""
    from apps.core.lock_order import lock_makerspaces
    from apps.makerspaces.platform import feature_enabled
    from apps.integrations.notification_links import local_link
    from apps.notifications.emit import emit_notification
    from apps.tenant_migration.gate_runtime import fanout_tenant_write
    from config.locale_resolution import override_for

    spaces = affected_spaces(channel, row) if spaces is None else spaces
    message = message or partial(_sender_message, channel)
    counts = {}
    for space in spaces.order_by("pk"):
        try:
            # A space frozen for a move is skipped, so no row lands outside its export.
            with fanout_tenant_write(space.pk, operation="sender_change_notice", counts=counts) as open_here:
                if not open_here:
                    continue
                # A space with the organisation sender switched off never used it.
                if channel == "organization_email" and not feature_enabled(space, ORGANIZATION_FEATURE):
                    continue
                with transaction.atomic(), override_for(makerspace=space):
                    lock_makerspaces((space.pk,), role="write")
                    title, body = message()
                    # After the commit; it reaches the in-app inbox of the space's managers.
                    emit_notification(space, event=event, level="warning", title=title, body=body,
                                      url_path=local_link(space, "admin", "settings"), required=required)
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


def _announce_removal(sender, instance, **kwargs):
    """Before the delete, while a removed organisation still names the events it co-hosts."""
    if instance.sender_name or instance.reply_to:
        spaces = open_spaces().filter(pk__in=list(
            affected_spaces("organization_email", instance).values_list("pk", flat=True)))
        transaction.on_commit(partial(tell_spaces, "organization_email", instance, spaces=spaces))


def connect():
    from django.apps import apps

    for label in SENDERS:
        model = apps.get_model(label)
        pre_save.connect(_remember, sender=model, dispatch_uid=f"sender-change-before:{label}")
        post_save.connect(_announce, sender=model, dispatch_uid=f"sender-change-after:{label}")
    pre_delete.connect(_announce_removal, sender=apps.get_model("integrations.OrganizationEmailSender"),
                       dispatch_uid="sender-change-removed")
