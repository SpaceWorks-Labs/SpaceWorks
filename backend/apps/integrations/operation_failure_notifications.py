"""Nonrecursive operator mail uses platform credentials and redacted source receipts."""
from django.db.models import Q
from django.utils.translation import gettext
from apps.accounts import rbac
from apps.accounts.models import User
from apps.audit.models import AuditLog
from .notification_catalog_operations import BODY, LABELS
from .operation_failure_policy import SOURCE


def _platform(receipt):
    return receipt.makerspace_id is None or receipt.meta.get("escalation", False)


def _recipients(receipt):
    rows = User.objects.filter(is_active=True, access_status="active", is_tenant_dump_stub=False,
        retired_at__isnull=True, merged_into__isnull=True)
    if _platform(receipt):
        return rows.filter(Q(is_superuser=True) | Q(role="superadmin"))
    from apps.makerspaces.models import MakerspaceMembership
    ids = rbac.scope_notification_policy(MakerspaceMembership.staff_tracks.all(),
        makerspace_id=receipt.makerspace_id).filter(status="active").values("user_id")
    return [user for user in rows.filter(pk__in=ids)
        if rbac.can(user, rbac.Action.MANAGE_MAKERSPACE, receipt.makerspace_id) or (
            receipt.meta.get("event") == "evidence_cleanup_failed"
            and rbac.can(user, rbac.Action.UPLOAD_EVIDENCE, receipt.makerspace_id))]


def _authorized(receipt, user_id):
    if receipt.action not in {"operations.failure_alerted", "operations.quota_warning"}:
        return False
    if receipt.action == "operations.failure_alerted" and AuditLog.objects.filter(
            action="operations.failure_recovered", makerspace_id=receipt.makerspace_id,
            meta__incident_id=receipt.meta.get("incident_id")).exists():
        return False
    if not _platform(receipt):
        from apps.makerspaces.servability import is_servable
        if not is_servable(receipt.makerspace):
            return False
    return any(user.pk == user_id for user in _recipients(receipt))


def _event(receipt):
    return "failure_escalated" if receipt.meta.get("escalation") else receipt.meta["event"]


def queue(receipt):
    from .platform_mail_intents import queue as queue_mail
    from .notification_outbox import emit
    from apps.makerspaces.servability import is_servable
    event = _event(receipt)
    # A closed space takes no new notice (none would be sent), and its refusal must not undo the alert itself.
    in_space = bool(receipt.makerspace_id) and not _platform(receipt) and is_servable(receipt.makerspace)
    for user in _recipients(receipt):
        # The independent platform sender neither spends this tenant's exhausted
        # quota nor calls the failing integration. Its failures never recurse.
        if _platform(receipt) or rbac.can(user, rbac.Action.MANAGE_MAKERSPACE, receipt.makerspace_id):
            queue_mail(receipt, user, source_kind=SOURCE, stream="operations", event=event)
        if in_space and event != "quota_warning":
            emit(makerspace=receipt.makerspace, recipient=user, feature="api_access", stream="accounts",
                event=event, audience="member", source_kind=SOURCE, source_id=str(receipt.pk),
                revision=str(receipt.event_uuid), subject=receipt,
                dedup_key=f"attention:{receipt.pk}:{user.pk}", rendered={})


def eligible(envelope):
    receipt = rbac.scope_notification_policy(AuditLog.objects.all(),
        makerspace_id=envelope.makerspace_id).filter(pk=envelope.source_id).first()
    return bool(receipt and str(receipt.event_uuid) == envelope.revision
        and envelope.event == _event(receipt) and _authorized(receipt, envelope.recipient_id))


def render(envelope):
    from .email_templates import render as render_template
    from .email_templates_registry_helpers import bag
    from .notification_links import local_link
    message = render_template(envelope.makerspace, "accounts", "staff", envelope.event,
        {"makerspace": bag(name=envelope.makerspace.name), **getattr(envelope, "context", {})}, recipient=envelope.recipient)
    return {"subject": message["subject"], "text": message["text_body"], "html": message["html_body"],
        "link": local_link(envelope.makerspace, "admin")}


def prepare(log):
    receipt = AuditLog.objects.select_related("makerspace").filter(pk=log.source_id).first()
    if not receipt or log.event != _event(receipt) or not _authorized(receipt, log.recipient_id):
        return False
    # Decision 2286: a failed backup also reaches the server owner's own address before it is verified.
    from apps.operations.operator_alerts import installer_account_id
    users = User.objects.filter(pk=log.recipient_id)
    if not (log.event == "backup_failed" and _platform(receipt) and log.recipient_id == installer_account_id()):
        users = users.filter(email_verified_at__isnull=False)
    user = users.first()
    if not user or not user.email:
        return False
    from .email_preferences import suppressed
    if suppressed(None, user.email) or (receipt.makerspace_id and not _platform(receipt)
            and suppressed(receipt.makerspace, user.email)):
        return False
    if _platform(receipt):
        from apps.accounts.platform_notice_preferences import enabled
        if not enabled(user, "platform." + log.event):
            return False
    if not _platform(receipt) and not rbac.can(user, rbac.Action.MANAGE_MAKERSPACE, receipt.makerspace_id):
        return False
    if receipt.makerspace_id and not _platform(receipt) and log.event != "quota_warning":
        from .notification_personal_policy import personal_enabled
        from .notification_catalog import is_notification_enabled
        if not personal_enabled(receipt.makerspace, user.pk, "api_access", "email", event=log.event):
            return False
        if not is_notification_enabled(receipt.makerspace, "api_access", "email"):
            return False
    from .delivery_content import render as render_mail
    from config.locale_resolution import override_for
    with override_for(user=user):
        if receipt.makerspace_id and not _platform(receipt) and log.event != "quota_warning":
            from types import SimpleNamespace
            message = render(SimpleNamespace(makerspace=receipt.makerspace, recipient=user, event=log.event))
            render_mail(log, to_email=user.email, subject=message["subject"], text_body=message["text"], html_body=message["html"])
        elif log.event == "quota_warning":
            from .operational_notice_settings import render as platform_render
            message = platform_render(receipt, log.event, body=gettext(
                # A percent sign, not a format code. xgettext:no-python-format
                "This space has used {threshold}% of {quota_key} for {period}. Sign in to review usage and limits."
            ))
            from .models_email import EmailTemplate
            if rbac.scope_notification_policy(EmailTemplate.objects.all(), makerspace_id=receipt.makerspace_id).filter(
                    stream="accounts", audience="staff", key="quota_warning", is_active=True).exists():
                from types import SimpleNamespace
                message = render(SimpleNamespace(makerspace=receipt.makerspace, recipient=user, event=log.event,
                    context={key: receipt.meta[key] for key in ("threshold", "quota_key", "period")}))
            render_mail(log, to_email=user.email, subject=message["subject"], text_body=message["text"])
        else:
            from .operational_notice_settings import render as platform_render
            message = platform_render(receipt, log.event)
            render_mail(log, to_email=user.email, subject=message["subject"], text_body=message["text"])
    return True


def register():
    from .delivery_sources import DeliverySource, register as register_mail
    from .notification_sources import NotificationSource, register_source
    register_mail(SOURCE, DeliverySource(prepare, digestible=False))
    register_source(SOURCE, NotificationSource(eligible, render))
