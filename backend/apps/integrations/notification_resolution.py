"""Live personal audience/channel resolution; no inference from an email address."""
from dataclasses import dataclass

from apps.accounts import rbac
from apps.integrations.dispatch_policy import email_module_blocks
from apps.integrations.email_preferences import blocked_reason
from apps.integrations.models_endpoints import ChannelConfiguration, NotificationEndpoint
from apps.makerspaces.platform import feature_enabled, module_enabled
from apps.notifications.preferences import mandatory_email
from .notification_personal_policy import personal_enabled, preference_for, consented_channels
from .after_leaving import admits, mail_only
from .notification_sources import source_eligible
from apps.hardware_requests.notifications_p2_email import allowed as EQUIPMENT_EMAIL_POLICY

LEGACY_STAFF_EMAIL_SOURCES = {
    "hardware_requests": {"hardware.request", "hardware.loan_reminder", "hardware.problem_report", "hardware.charge"},
    "printing": {"machines.service"},
    "maintenance": {"machines.maintenance"},
    "stock": {"machines.procurement"},
    "certifications": {"machines.certification", "machines.certification_summary", "machines.access_grant"},
    "events": {"events.lifecycle"},
    "bookings": {"bookings.lifecycle"},
}


@dataclass(frozen=True)
class DeliveryTarget:
    channel: str
    endpoint: object = None


def policy_rows(model, space):
    return rbac.scope_notification_policy(model.objects.all(), makerspace_id=space.pk)


def eligible(envelope):
    from .security_purpose import designated, eligible as security_eligible
    if designated(envelope):
        return security_eligible(envelope)
    from apps.makerspaces.servability import is_servable
    from .notification_own_data import about_own_data
    from .recipients_owners import owner_accounts
    envelope.refresh_from_db()
    if not envelope.recipient_id:
        return False
    if getattr(envelope, "source_kind", "") == "platform.hosting_invoice":
        return source_eligible(envelope)
    space = envelope.makerspace
    space.refresh_from_db()
    owner_ok = admits(space, envelope)  # membership, or a listed message about their own money or claim (2426)
    if not owner_ok and envelope.source_kind == "membership.application":
        from apps.makerspaces.notifications_p2_members import reapplication_owner_eligible
        owner_ok = reapplication_owner_eligible(envelope)
    own_data = about_own_data(envelope.source_kind, envelope.event)
    if own_data:  # also after the membership has ended
        owner_ok = owner_accounts().filter(pk=envelope.recipient_id).exists()
    if mandatory_email(envelope.stream, envelope.event):
        from apps.accounts.models import User
        owner_ok = User.objects.filter(pk=envelope.recipient_id, is_active=True, access_status="active",
            is_tenant_dump_stub=False).exists() and not rbac.personal_notification_membership_refused(envelope.recipient, space.pk)
    if not is_servable(space) or not owner_ok:
        return False
    if not source_eligible(envelope):
        return False
    if envelope.audience == "requester" and not own_data and not mandatory_email(envelope.stream, envelope.event):
        from .destinations import NotificationScope
        from .recipients import has_selection, requester_selected
        scope = NotificationScope.from_dict(envelope.scope)
        if (has_selection(space, envelope.feature, envelope.event, scope)
                and not requester_selected(space, envelope.feature, envelope.event, scope)):
            return False
    from .recipients import feature_available
    if not mandatory_email(envelope.stream, envelope.event) and not feature_available(
        space, envelope.feature, source_kind=envelope.source_kind, event=envelope.event,
    ):
        return False
    if envelope.audience == "staff" and envelope.source_kind != "notification.digest":
        if envelope.source_kind in {"event.reimbursement.queue", "finance.event_payout.review"}:
            # These registered sources resolve AND recheck exact review authority;
            # an event delegate need not hold the general MANAGE_EVENTS action.
            return True
        from .destinations import NotificationScope
        from .staff_notifications import staff_user_ids_for_feature
        return envelope.recipient_id in staff_user_ids_for_feature(
            space, envelope.feature, envelope.event, NotificationScope.from_dict(envelope.scope),
        )
    return True


def email_eligible(envelope):
    from .notification_rules import is_requester_muted
    if envelope.audience != "staff" and (envelope.source_kind in {"hardware.outcome", "bookings.outcome"} or envelope.feature == "events"):
        if is_requester_muted(envelope.makerspace, envelope.stream, envelope.event):
            return False
    from .notification_direct_mail import reserved
    if reserved(envelope):
        return False
    from apps.hardware_requests.notifications_p2_email import proven_address
    if EQUIPMENT_EMAIL_POLICY(envelope) is False:
        return False
    user = envelope.recipient
    user.refresh_from_db()
    if envelope.source_kind in {"bookings.lifecycle", "bookings.reminder"}:
        from apps.bookings.notification_owner_mailbox import email_reserved
        if email_reserved(envelope):
            return False
    verified = user.email_verified_at or proven_address(envelope) or legacy_staff_email_allowed(envelope)
    return bool((user.email or "").strip() and verified and not email_module_blocks(
        envelope.makerspace, envelope.stream, envelope.event,
    ) and not blocked_reason(envelope.makerspace, user.email, user_id=user.pk,
                            feature=envelope.feature, stream=envelope.stream, event=envelope.event))


def legacy_staff_email_allowed(envelope):
    """Only existing operational audiences may use an unverified staff mailbox."""
    if (envelope.audience != "staff" or envelope.source_kind not in LEGACY_STAFF_EMAIL_SOURCES.get(envelope.feature, set())
            or envelope.event in {"broadcast", "campaign"}):
        return False
    from .destinations import NotificationScope
    from .staff_notifications import staff_user_ids_for_feature
    from apps.makerspaces.models import MakerspaceMembership
    user = envelope.recipient
    membership = rbac.scope_notification_policy(
        MakerspaceMembership.staff_tracks.all(), makerspace_id=envelope.makerspace.pk,
    ).select_related("assigned_role").filter(
        user=user, status="active", receives_notifications=True).first()
    return bool(user.is_active and user.access_status == "active" and not user.is_tenant_dump_stub
        and rbac.actions_for_membership(membership)
        and user.pk in staff_user_ids_for_feature(envelope.makerspace, envelope.feature,
            envelope.event, NotificationScope.from_dict(envelope.scope)))


def endpoint_current(endpoint):
    """Effective provider proof, shared by delivery and the connection API."""
    if endpoint is None:
        return False
    config = endpoint.configuration
    return bool(endpoint.makerspace_id == config.makerspace_id
                and endpoint.channel == config.channel
                and endpoint.verification_state == "verified" and endpoint.verified_at
                and endpoint.consented_at and endpoint.revoked_at is None
                and config.enabled and config.personal_enabled
                and endpoint.provider == config.provider
                and endpoint.integration_generation == config.generation
                and endpoint.integration_identity == config.integration_identity)


def endpoint_eligible(endpoint, envelope):
    if endpoint is None:
        return False
    endpoint.refresh_from_db()
    endpoint.configuration.refresh_from_db()
    return bool(endpoint.user_id == envelope.recipient_id
                and endpoint.makerspace_id == envelope.makerspace_id and endpoint_current(endpoint))


def selected_policy(envelope):
    if getattr(envelope, "source_kind", "") == "platform.hosting_invoice":
        return ["in_app"], False
    if left := mail_only(envelope):
        return left
    space, user = envelope.makerspace, envelope.recipient
    preference = preference_for(space, user, envelope.feature)
    if preference:
        return preference.channels, preference.email_fallback
    from .notification_catalog_programme_updates import descriptor, GALLERY_EVENTS
    if getattr(envelope, "source_kind", "") == "operations.attention":
        return ["in_app"], False
    if descriptor(getattr(envelope, "source_kind", ""), getattr(envelope, "event", "")):
        return (["in_app"], False) if envelope.event in GALLERY_EVENTS else (["email", "in_app"], True)
    if getattr(envelope, "source_kind", "") == "hardware.outcome" and envelope.audience == "staff":
        return ["in_app"], False
    if getattr(envelope, "source_kind", "") in {"accounts.staff_role", "accounts.authority_summary", "machines.operator_authority"}:
        return ["email", "in_app"], True
    if getattr(envelope, "source_kind", "") in {"event.reimbursement.queue", "finance.event_payout.review", "events.certificate_batch"}:
        return ["in_app"], False
    if envelope.feature == "presence":
        return ["in_app", "native_push"], False
    addressed = consented_channels(space, user)
    managers = rbac.effective_actions(user, space.pk) & {
        "manage_makerspace", "edit_inventory", "manage_machines", "manage_events", "manage_bookings",
    }
    telegram = policy_rows(NotificationEndpoint, space).filter(user=user, channel="telegram", revoked_at=None).first()
    if managers and endpoint_eligible(telegram, envelope):
        return ["telegram", *addressed], True
    if managers:
        return ["email", *addressed], True
    return ["email", "in_app", *addressed], True


def _passes_settings(envelope):
    """Mail that the space's settings cannot switch off (decision 2378 for a person's own data)."""
    from .notification_own_data import about_own_data
    return mandatory_email(envelope.stream, envelope.event) or about_own_data(envelope.source_kind, envelope.event)


def target_eligible(envelope, channel, endpoint=None):
    if envelope.source_kind == "operations.attention" and channel != "in_app":
        return False  # independent platform EmailLog owns the other leg
    from .notification_catalog_programme_updates import descriptor
    programme = descriptor(envelope.source_kind, envelope.event)
    if programme and channel not in programme["media"]:
        return False
    from .security_purpose import designated, target_eligible as security_target
    if designated(envelope):
        return security_target(envelope, channel, endpoint)
    if getattr(envelope, "source_kind", "") == "platform.hosting_invoice":
        return channel == "in_app" and module_enabled(envelope.makerspace, "notifications") and feature_enabled(
            envelope.makerspace, "notifications.member_inbox")
    if not personal_enabled(envelope.makerspace, envelope.recipient_id, envelope.feature, channel,
                            stream=envelope.stream, event=envelope.event):
        return False
    from .notification_catalog import is_notification_enabled, receipt_email_default
    config = policy_rows(ChannelConfiguration, envelope.makerspace).filter(channel=channel).first()
    configured_off = config is not None and not (config.enabled and config.personal_enabled)
    if channel == "email":
        mandatory = _passes_settings(envelope)
        if configured_off and not mandatory:
            return False
        receipt = envelope.feature == "payments" and envelope.event == "payment_received" and receipt_email_default(envelope.makerspace)
        return email_eligible(envelope) and (mandatory or receipt or is_notification_enabled(envelope.makerspace, envelope.feature, channel))
    if configured_off or not personal_enabled(envelope.makerspace, envelope.recipient_id, envelope.feature, channel):
        return False
    from .notification_catalog_outcomes import default_on
    if not (default_on(envelope, channel) or is_notification_enabled(envelope.makerspace, envelope.feature, channel)):
        return False
    if channel in {"sms", "whatsapp"}:
        from .notification_addressed import eligible as addressed_eligible
        return addressed_eligible(envelope, channel, endpoint)
    if channel == "in_app":
        return module_enabled(envelope.makerspace, "notifications") and feature_enabled(envelope.makerspace, "notifications.member_inbox")
    if channel == "native_push":
        from .models_push import PushDevice
        from .push import push_configured
        return (feature_enabled(envelope.makerspace, "mobile.push") and push_configured()
                and PushDevice.objects.filter(makerspace=envelope.makerspace,
                    user_id=envelope.recipient_id, active=True, device_grant__status="active").exists())
    # Room/chat providers keep their existing optional notification-module policy.
    from .dispatch_channels import channel_module_blocks
    if not module_enabled(envelope.makerspace, "notifications") or channel_module_blocks(envelope.makerspace, channel):
        return False
    from .notification_providers import provider_for
    return endpoint_eligible(endpoint, envelope) and provider_for(endpoint.configuration) is not None


def resolve(envelope, *, fallback=False):
    from .security_purpose import designated, resolve as security_resolve
    if designated(envelope):
        return security_resolve(envelope)
    if not eligible(envelope):
        return []
    channels, allow_fallback = selected_policy(envelope)
    if envelope.source_kind == "notification.test":
        channels = [c for c in channels if c == envelope.context.get("diagnostic_channel")]
        allow_fallback = False
    if envelope.stream == "account":
        channels = ["email"]  # mailbox authentication proofs never change mechanism
    if envelope.timing_policy == "digest" or envelope.source_kind == "notification.digest":
        channels = [channel for channel in channels if channel == "email"]
    targets = []
    for channel in channels:
        endpoint = None
        if channel == "sms":
            from .notification_sender import sms_sender
            from .notification_addressed import binding_current
            config = policy_rows(ChannelConfiguration, envelope.makerspace).filter(channel="sms").first()
            sender = sms_sender(config) if config else None
            if not sender or not binding_current(envelope, config, sender):
                continue
        elif channel not in ("email", "in_app", "native_push"):
            endpoint = policy_rows(NotificationEndpoint, envelope.makerspace).filter(
                user_id=envelope.recipient_id, channel=channel, revoked_at=None,
            ).first()
            bound = envelope.routing_snapshot.get(channel)
            if not endpoint or bound != {"id": endpoint.pk, "generation": endpoint.integration_generation,
                                          "provider": endpoint.provider, "identity": endpoint.integration_identity}:
                continue
        if target_eligible(envelope, channel, endpoint):
            targets.append(DeliveryTarget(channel, endpoint))
    mandatory = _passes_settings(envelope)
    tenant = policy_rows(ChannelConfiguration, envelope.makerspace).filter(channel="email").first()
    may_fallback = allow_fallback and (tenant is None or tenant.email_fallback)
    from .reminder_routing import choose, is_single_route
    single = is_single_route(envelope)
    # A routed reminder weighs email as the last candidate up front, not only after failures.
    if (mandatory or (may_fallback and (not targets or fallback or single))) and target_eligible(envelope, "email"):
        if not any(t.channel == "email" for t in targets):
            targets.append(DeliveryTarget("email"))
    return choose(envelope, targets, channels) if single else targets


def whatsapp_template(delivery, now=None):
    """Only authenticated inbound messages open the customer service window."""
    from .notification_wa_window import in_session_window
    from .models_endpoints import WhatsAppTemplate, binding_for_feature
    endpoint = delivery.endpoint
    if in_session_window(endpoint, now=now):
        return None
    return binding_for_feature(WhatsAppTemplate.objects.filter(configuration=endpoint.configuration,
        event=delivery.envelope.event, audience=delivery.envelope.audience,
        locale=delivery.envelope.context.get("locale", "en"), approved=True, needs_review=False),
        delivery.envelope.feature)
