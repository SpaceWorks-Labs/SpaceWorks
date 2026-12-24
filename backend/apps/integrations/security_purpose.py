"""605(a)/606(3): receipt authority for security transport, never domain authority.

Only these source/event pairs can bypass optional choices and quiet hours. Transport
configuration, proven destinations, legal suppression and revocation still apply.
The mailbox intent is reserved first by the producer; these envelopes add media.
"""
from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from django.utils.translation import gettext, gettext_noop

ALERT_SOURCE = "accounts.security_medium"
AUTHORITY_SOURCE = "accounts.authority_medium"
ALERT_EVENTS = frozenset({"security_login_new_device", "security_password_changed",
                         "security_mfa_changed"})
AUTHORITY_EVENTS = frozenset({"staff_role_changed", "staff_role_revoked", "access_restricted",
                             "access_restored", "authority_changed"})
CHAT_CHANNELS = ("telegram", "slack", "mattermost", "discord")
CHANNELS = ("sms", "whatsapp", "native_push", *CHAT_CHANNELS)
SUBJECT = gettext_noop("Review your account security")
BODY = gettext_noop("Your account security or authority changed. Sign in to review your account. "
                    "If you did not expect this change, contact the platform operator.")


def alert_event(kind):
    """The envelope event of an alert. A changed address travels as a changed way in: every medium sends the same
    fixed text, so it needs no catalogue rows and no choice of its own."""
    from apps.accounts.login_security_contract import ALERT_EMAIL_CHANGED, ALERT_MFA_CHANGED
    from apps.accounts.security_alerts import EVENTS

    return EVENTS.get(ALERT_MFA_CHANGED if kind == ALERT_EMAIL_CHANGED else kind)


def designated(envelope):
    return ((envelope.source_kind == ALERT_SOURCE and envelope.stream == "account"
             and envelope.event in ALERT_EVENTS)
            or (envelope.source_kind == AUTHORITY_SOURCE and envelope.stream in {"account", "accounts", "organization"}
                and envelope.event in AUTHORITY_EVENTS))


def eligible(envelope):
    envelope.refresh_from_db()
    if not designated(envelope) or envelope.audience != "member" or envelope.feature != "api_access":
        return False
    from apps.accounts.models import User
    user = User.objects.filter(pk=envelope.recipient_id, is_tenant_dump_stub=False,
        merged_into__isnull=True, retired_at__isnull=True, account_purged_at__isnull=True).first()
    if user is None:
        return False
    envelope.recipient = user
    envelope.makerspace.refresh_from_db(fields=["enabled_modules", "enabled_features"])
    if envelope.source_kind == ALERT_SOURCE:
        from apps.accounts.models_login_risk import SecurityAlert
        alert = SecurityAlert.objects.filter(pk=envelope.source_id, user=user,
            expires_at__gt=timezone.now()).first()
        return bool(alert and alert_event(alert.kind) == envelope.event
                    and str(alert.pk) == envelope.revision)
    from apps.audit.models import AuditLog
    receipt = AuditLog.objects.filter(pk=envelope.source_id, action="account.authority_notice_queued",
        target_type="accounts.user", target_id=str(user.pk)).first()
    return bool(receipt and receipt.meta.get("recipient_id") == user.pk
                and receipt.meta.get("event") == envelope.event
                and str(receipt.event_uuid) == envelope.revision)


def owner_allowed(space, user_id, envelope=None):
    """Provider rechecks use the same receipt proof, without granting domain access."""
    if envelope is not None and designated(envelope):
        return (envelope.makerspace_id == space.pk and envelope.recipient_id == user_id
                and eligible(envelope))
    from .recipients_owners import eligible_owner
    return eligible_owner(space, user_id)


def security_template(binding):
    return binding.event in ALERT_EVENTS | AUTHORITY_EVENTS and binding.feature in {"", "api_access"}


def template_body_allowed(binding, body):
    if not security_template(binding):
        return True
    from django.utils.translation import override
    with override(binding.locale):
        return binding.variables == [] and body == gettext(BODY)


def device_allowed(device, envelope):
    """Keep all attestation/binding checks; a lost role is not an unverified device."""
    from apps.accounts.staff_identity import is_person
    if not eligible(envelope):
        return False
    grant, user = device.device_grant, envelope.recipient
    registration = grant.registration
    bound = envelope.routing_snapshot.get("security_devices", [])
    return bool(is_person(user) and device.pk in bound and device.active
        and device.invalidated_at is None and device.user_id == user.pk
        and device.makerspace_id == envelope.makerspace_id
        and grant.status == "active" and grant.revoked_at is None and grant.user_id == user.pk
        and grant.credential_generation == user.credential_generation
        and grant.authority in {"member", "staff"}
        and (grant.authority == "member" and grant.staff_makerspace_id is None
             or grant.authority == "staff" and grant.staff_makerspace_id == envelope.makerspace_id)
        and registration.status == "approved" and registration.revoked_at is None
        and registration.makerspace_id in (None, envelope.makerspace_id)
        and grant.app_id == registration.app_id and grant.platform == registration.platform
        and grant.environment == registration.environment == device.environment
        and device.provider == ("apns" if grant.platform == "apple" else "fcm")
        and grant.platform in {"apple", "android"} and grant.attested_at is not None
        and grant.signing_identity and grant.attestation_subject_fingerprint
        and (not registration.signing_identities or grant.signing_identity in registration.signing_identities))


def target_eligible(envelope, channel, endpoint=None):
    from apps.makerspaces.platform import feature_enabled
    if channel not in CHANNELS or not eligible(envelope):
        return False
    if channel in {"sms", "whatsapp"}:
        from .notification_addressed import eligible as addressed
        return addressed(envelope, channel, endpoint)
    if channel in CHAT_CHANNELS:
        from apps.makerspaces.platform import module_enabled
        from apps.makerspaces.servability import is_servable
        from .dispatch_channels import channel_module_blocks
        from .notification_resolution import endpoint_eligible
        from .notification_providers import provider_for
        return bool(module_enabled(envelope.makerspace, "notifications")
            and is_servable(envelope.makerspace)
            and not channel_module_blocks(envelope.makerspace, channel)
            and endpoint_eligible(endpoint, envelope) and not endpoint.configuration.activation_hold
            and provider_for(endpoint.configuration) is not None)
    from .models_push import PushDevice
    from .push import push_configured
    if not feature_enabled(envelope.makerspace, "mobile.push") or not push_configured():
        return False
    return any(device_allowed(device, envelope) for device in PushDevice.objects.filter(
        makerspace=envelope.makerspace, user_id=envelope.recipient_id, active=True
    ).select_related("device_grant__registration"))


def resolve(envelope):
    from .notification_resolution import DeliveryTarget, policy_rows
    from .models_endpoints import ChannelConfiguration, NotificationEndpoint
    from .notification_addressed import binding_current
    from .notification_sender import sms_sender
    if not eligible(envelope):
        return []
    result = []
    for channel in CHANNELS:
        endpoint = None
        if channel == "sms":
            config = policy_rows(ChannelConfiguration, envelope.makerspace).filter(channel=channel).first()
            sender = sms_sender(config) if config else None
            if not sender or not binding_current(envelope, config, sender):
                continue
        elif channel == "whatsapp" or channel in CHAT_CHANNELS:
            endpoint = policy_rows(NotificationEndpoint, envelope.makerspace).filter(
                user_id=envelope.recipient_id, channel=channel, revoked_at=None).first()
            if not endpoint or envelope.routing_snapshot.get(channel) != {
                "id": endpoint.pk, "generation": endpoint.integration_generation,
                "provider": endpoint.provider, "identity": endpoint.integration_identity,
            }:
                continue
        if target_eligible(envelope, channel, endpoint):
            result.append(DeliveryTarget(channel, endpoint))
    return result


def render(envelope):
    return {"subject": gettext(SUBJECT), "text": gettext(BODY)}


def mailbox_attempted(envelope):
    """Separate workers may race: reserve mail first and admit media after its attempt.

    A suppressed, failed or ambiguous mailbox attempt still releases other media.
    Requiring mailbox success would silently discard their independent security value.
    """
    if not eligible(envelope):
        return True
    user = envelope.recipient
    if not user.email or not user.email_verified_at:
        return True
    if envelope.source_kind == ALERT_SOURCE:
        from apps.accounts.models_login_risk import SecurityAlert
        # "skipped" and "expired" end without an attempt: no mail will follow, so nothing is left to wait for.
        return SecurityAlert.objects.filter(pk=envelope.source_id, user_id=user.pk).filter(
            Q(delivery_attempts__gt=0) | Q(delivery_state__in=("skipped", "expired"))).exists()
    from .models_email import EmailLog
    return EmailLog.objects.filter(source_kind="accounts.authority_change", source_id=envelope.source_id,
        recipient_id=user.pk).exclude(status="pending", attempts=0).exists()


def media_tenant_ids(user_id):
    from .models_endpoints import NotificationEndpoint
    from .models_messaging_consent import MessagingConsent
    from .models_push import PushDevice
    from apps.tenant_rls.context import capability_context

    with capability_context("notification_fanout", label="security-purpose-media"):
        ids = set(NotificationEndpoint.objects.filter(user_id=user_id, channel__in=("whatsapp", *CHAT_CHANNELS),
            revoked_at=None, verification_state="verified", verified_at__isnull=False, consented_at__isnull=False
            ).values_list("makerspace_id", flat=True))
        ids.update(MessagingConsent.objects.filter(user_id=user_id, channel="sms", action="opted_in")
                   .values_list("makerspace_id", flat=True))
        ids.update(PushDevice.objects.filter(user_id=user_id, active=True).values_list("makerspace_id", flat=True))
    return ids


@transaction.atomic
def queue(user, source, *, alert=False, event=None):
    """Snapshot only existing verified media; reconnecting never acquires old work."""
    from .models_push import PushDevice
    from .models_contract import NotificationEnvelope
    from apps.makerspaces.models import Makerspace
    from .notification_outbox import emit
    kind = ALERT_SOURCE if alert else AUTHORITY_SOURCE
    event = alert_event(source.kind) if alert else event
    if event not in (ALERT_EVENTS if alert else AUTHORITY_EVENTS):
        return
    if alert:
        if source.user_id != user.pk:
            return
    elif (source.action != "account.authority_notice_queued" or source.meta.get("recipient_id") != user.pk
          or source.meta.get("event") != event):
        return
    from apps.tenant_rls.context import capability_context
    # A tenant-bound access mutation still notifies this account's verified media in
    # other spaces. The existing audited fan-out capability never selects other people.
    with capability_context("notification_fanout", label="security-purpose-media"):
        ids = media_tenant_ids(user.pk)
        from apps.core.lock_order import lock_makerspaces

        lock_makerspaces(ids, role="write", for_pii=True)
        for space in Makerspace.objects.filter(pk__in=ids).order_by("pk"):
            # These queries discover proven personal destinations, never a tenant audience.
            envelope = emit(makerspace=space, recipient=user, feature="api_access", stream="account" if alert else (
                "organization" if event == "authority_changed" else "accounts" if event.startswith("staff_role_") else "account"),
                event=event, audience="member", source_kind=kind, source_id=str(source.pk),
                revision=str(source.pk) if alert else str(source.event_uuid),
                dedup_key=f"security-medium:{kind}:{source.pk}:{space.pk}:{user.pk}", rendered={})
            # Persist inside the producer transaction, before the on_commit worker runs, on the envelope as it is
            # now: emit() answers an existing one for a repeated dedup key, and a stale copy would overwrite its routing.
            envelope = NotificationEnvelope.objects.select_for_update().get(pk=envelope.pk)
            if "security_devices" not in envelope.routing_snapshot:
                envelope.routing_snapshot["security_devices"] = list(PushDevice.objects.filter(
                    makerspace=space, user=user, active=True).values_list("pk", flat=True))
                envelope.mandatory = True
                envelope.save(update_fields=["routing_snapshot", "mandatory"])



def register():
    from .notification_sources import NotificationSource, register_source
    for kind in (ALERT_SOURCE, AUTHORITY_SOURCE):
        register_source(kind, NotificationSource(eligible, render))
