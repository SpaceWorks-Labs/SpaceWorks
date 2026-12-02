"""Same-loan verified contact mail; an inert principal never gains personal channels."""
from types import SimpleNamespace
from apps.accounts import rbac
from apps.audit.models import AuditLog
from apps.integrations.notification_catalog import is_notification_enabled
from apps.integrations.notification_rules import is_requester_muted
from .models import HardwareRequest, PublicProblemReport

SOURCE = "hardware.outcome_contact"


def _row(receipt, event):
    action = rbac.Action.ACCEPT_REQUEST if event == "return_due_changed" else rbac.Action.EDIT_INVENTORY
    if not receipt.actor or not rbac.can(receipt.actor, action, receipt.makerspace_id):
        return None
    if event == "return_due_changed" and receipt.action == "request.return_due_updated":
        row = rbac.scope_notification_policy(HardwareRequest.objects.all(), makerspace_id=receipt.makerspace_id).filter(
            pk=receipt.target_id, status__in=["accepted", "issued", "partially_returned"]).first()
        if not row or (row.return_due_at.isoformat() if row.return_due_at else None) != receipt.meta.get("return_due_at"):
            return None
        if rbac.scope_notification_policy(AuditLog.objects.all(), makerspace_id=receipt.makerspace_id).filter(action=receipt.action,
                target_id=receipt.target_id, target_type=receipt.target_type, pk__gt=receipt.pk).exists():
            return None
        return row
    if event == "problem_report_triaged" and receipt.action == "problem_report.triaged":
        report = rbac.scope_notification_policy(PublicProblemReport.objects.all(), makerspace_id=receipt.makerspace_id).filter(
            pk=receipt.target_id, outcome__in=["damaged", "missing", "needs_fix"], resolved_at__isnull=False).first()
        return report.request if report else None


def notify(row, event, receipt, context):
    if not (row.anonymous_idempotency_key_fingerprint and row.requester_contact_verified and row.requester_contact_email):
        return
    from apps.integrations.models_email import EmailLog
    if rbac.scope_notification_policy(EmailLog.objects.all(), makerspace_id=row.makerspace_id).filter(
            source_kind=SOURCE, source_id=receipt.pk).exists():
        return
    from apps.integrations.notification_catalog_outcomes import render
    message = render(SimpleNamespace(makerspace=row.makerspace, recipient=None, audience="requester", stream="hardware",
        event=event, context=context))
    from apps.integrations.dispatch import dispatch_email
    dispatch_email(makerspace=row.makerspace, to_email=row.requester_contact_email, feature="hardware_requests",
        stream="hardware", event=event, audience="requester", source_kind=SOURCE, source_id=receipt.pk,
        source_metadata={"context": context}, subject=message["subject"], text_body=message["text"], html_body=message["html"])


def prepare(log):
    from apps.makerspaces.servability import is_servable
    receipt = rbac.scope_notification_policy(AuditLog.objects.all(), makerspace_id=log.makerspace_id).filter(pk=log.source_id).first()
    row = _row(receipt, log.event) if receipt else None
    if not row or not (row.anonymous_idempotency_key_fingerprint and row.requester_contact_verified
            and row.requester_contact_email == log.to_email and is_servable(row.makerspace)):
        return False
    if not is_notification_enabled(row.makerspace, "hardware_requests", "email") or is_requester_muted(row.makerspace, "hardware", log.event):
        return False
    from apps.integrations.notification_catalog_outcomes import render
    from apps.integrations.delivery_content import render as render_mail
    message = render(SimpleNamespace(makerspace=row.makerspace, recipient=None, audience="requester", stream="hardware",
        event=log.event, context=log.source_metadata.get("context", {})))
    render_mail(log, to_email=row.requester_contact_email, subject=message["subject"], text_body=message["text"], html_body=message["html"])
    return True


def register():
    from apps.integrations.delivery_sources import DeliverySource, register as register_source
    register_source(SOURCE, DeliverySource(prepare))
