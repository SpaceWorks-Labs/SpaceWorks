"""Decision 605(a): rights-loss confirmations have receipt authority, never old grants.

The security purpose addresses only the affected person's current confirmed mailbox.
It does not reopen any domain read or general notification channel for that person.
"""
from django.db import transaction
from django.utils.translation import gettext, gettext_noop
from apps.audit import services as audit
from apps.audit.models import AuditLog
from apps.accounts.models import User

SOURCE = "accounts.authority_change"
SUBJECT = gettext_noop("Your Space Works authority changed")
BODY = gettext_noop("Your account access or staff authority changed. Sign in to review your account. "
                    "If you did not expect this change, contact the platform operator.")
EVENTS = {"staff_role_changed", "staff_role_revoked", "access_restricted", "access_restored", "authority_changed"}


@transaction.atomic
def record(actor, user, event, *, makerspace=None, subject=None, revision=None, organization_id=None):
    if event not in EVENTS:
        raise ValueError("Unsupported authority confirmation")
    receipt = audit.record(actor, "account.authority_notice_queued", makerspace=makerspace, target=user,
        meta={"event": event, "recipient_id": user.pk, "subject_id": str(subject.pk) if subject else str(user.pk),
              "revision": str(revision or ""), "organization_id": organization_id})
    from apps.integrations.platform_mail_intents import queue
    stream = "organization" if event == "authority_changed" else "accounts" if event.startswith("staff_role_") else "account"
    queue(receipt, user, source_kind=SOURCE, event=event, stream=stream)
    from apps.integrations.security_purpose import queue as queue_media
    queue_media(user, receipt, event=event)
    from .authority_summary_notices import enqueue
    enqueue(receipt, makerspace)
    return receipt


def prepare(log):
    receipt = AuditLog.objects.filter(pk=log.source_id, action="account.authority_notice_queued",
        target_type="accounts.user", target_id=str(log.recipient_id)).first()
    if receipt is None or receipt.meta.get("event") != log.event or log.event not in EVENTS:
        return False
    user = User.objects.filter(pk=log.recipient_id, is_tenant_dump_stub=False,
        email_verified_at__isnull=False, merged_into__isnull=True, retired_at__isnull=True).first()
    if user is None or not user.email:
        return False
    from config.locale_resolution import override_for
    from apps.integrations.delivery_content import render
    with override_for(user=user):
        render(log, to_email=user.email, subject=gettext(SUBJECT), text_body=gettext(BODY))
    return True


@transaction.atomic
def platform_gain(user):
    """A direct platform-admin writer emits an optional, default-on own-account fact."""
    receipt = audit.record(None, "account.platform_authority_granted", target=user)
    from .platform_notice_preferences import enabled
    if enabled(user, "accounts.platform_authority_granted"):
        from apps.integrations.platform_mail_intents import queue
        queue(receipt, user, source_kind="accounts.platform_authority", stream="accounts",
              event="platform_authority_granted")


def prepare_platform_gain(log):
    receipt = AuditLog.objects.filter(action="account.platform_authority_granted",
        target_type="accounts.user", target_id=str(log.recipient_id)).order_by("-pk").first()
    if receipt is None or str(receipt.pk) != str(log.source_id) or log.event != "platform_authority_granted":
        return False
    user = User.objects.filter(pk=log.recipient_id, is_active=True, access_status="active",
        is_tenant_dump_stub=False, merged_into__isnull=True, retired_at__isnull=True,
        email_verified_at__isnull=False).first()
    from .platform_notice_preferences import enabled
    if (user is None or not user.email or not (user.is_superuser or user.role == "superadmin")
            or not enabled(user, "accounts.platform_authority_granted")):
        return False
    from config.locale_resolution import override_for
    from apps.integrations.delivery_content import render
    with override_for(user=user):
        render(log, to_email=user.email, subject=gettext("Platform administrator authority granted"),
               text_body=gettext("Sign in to review your platform administrator authority."))
    return True


def register():
    from apps.integrations.delivery_sources import DeliverySource, register as register_source
    register_source(SOURCE, DeliverySource(prepare, digestible=False))
    register_source("accounts.platform_authority", DeliverySource(prepare_platform_gain, digestible=False))
    from apps.integrations.notification_sources import register_source as register_envelope
    from .authority_summary_notices import NOTICE_SOURCE
    register_envelope("accounts.authority_summary", NOTICE_SOURCE)
