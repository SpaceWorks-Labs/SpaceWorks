"""Manual deadline changes and liability triage; no broad standing exception."""
from zoneinfo import ZoneInfo
from django.utils.translation import gettext
from django.utils.dateparse import parse_datetime
from apps.accounts import rbac
from apps.audit.models import AuditLog
from apps.integrations.notification_sources import NotificationSource, register_source
from apps.integrations.notification_catalog_outcomes import render
from config import locale_resolution
from .models import HardwareRequest, PublicProblemReport
from .notifications_p2 import fanout, safe_adapter

SOURCE = "hardware.outcome"


def _date(value, space):
    if not value:
        return gettext("No deadline")
    return parse_datetime(value).astimezone(ZoneInfo(space.timezone)).strftime("%Y-%m-%d %H:%M %Z")


@safe_adapter
def due_changed(row, receipt):
    # "No deadline" is read by the borrower, so it is written in their language (the space's, without an account).
    borrower = row.requester if not row.anonymous_idempotency_key_fingerprint else None
    with locale_resolution.override_for(user=borrower, makerspace=row.makerspace):
        context = {"request_id": row.pk, "old_due": _date(receipt.meta["old_due_at"], row.makerspace),
            "new_due": _date(receipt.meta["return_due_at"], row.makerspace)}
    from .notification_outcome_contact import notify
    notify(row, "return_due_changed", receipt, context)
    return fanout(space=row.makerspace, feature="hardware_requests", stream="hardware", event="return_due_changed",
        kind=SOURCE, source=receipt.pk, version=str(receipt.event_uuid), subject=row,
        owner=row.requester if not row.anonymous_idempotency_key_fingerprint else None,
        own={}, rooms=False, context=context)


@safe_adapter
def triaged(report, receipt):
    # NO_ISSUE is an internal disposition; these three outcomes write liability.
    if report.outcome not in {"damaged", "missing", "needs_fix"}:
        return
    from .notification_outcome_contact import notify
    notify(report.request, "problem_report_triaged", receipt, {"outcome": report.outcome})
    return fanout(space=report.makerspace, feature="hardware_requests", stream="hardware",
        event="problem_report_triaged", kind=SOURCE, source=receipt.pk, version=str(receipt.event_uuid),
        subject=report, owner=report.requester, own={}, staff={}, rooms=False,
        context={"request_id": report.request_id, "outcome": report.outcome})


def current_subject(receipt, event):
    if event == "return_due_changed":
        model = HardwareRequest
        action, audit_action = rbac.Action.ACCEPT_REQUEST, "request.return_due_updated"
    elif event == "problem_report_triaged":
        model = PublicProblemReport
        action, audit_action = rbac.Action.EDIT_INVENTORY, "problem_report.triaged"
    else:
        return None
    if receipt.action != audit_action or receipt.target_type != model._meta.label_lower:
        return None
    if not receipt.actor or not rbac.can(receipt.actor, action, receipt.makerspace_id):
        return None
    rows = rbac.scope_notification_policy(model.objects.all(), makerspace_id=receipt.makerspace_id)
    rows = rows.filter(pk=receipt.target_id)
    if model is HardwareRequest:
        row = rows.filter(status__in=("accepted", "issued", "partially_returned")).first()
        if row is None or (row.return_due_at.isoformat() if row.return_due_at else None) != receipt.meta.get("return_due_at"):
            return None
        # A later deadline edit invalidates the old notice even if the date returns.
        newer = rbac.scope_notification_policy(AuditLog.objects.all(), makerspace_id=receipt.makerspace_id).filter(
            target_type=receipt.target_type, target_id=receipt.target_id, action=receipt.action, pk__gt=receipt.pk,
        )
        return None if newer.exists() else row
    outcome = receipt.meta.get("outcome")
    if outcome in {"damaged", "missing", "needs_fix"}:
        return rows.filter(resolved_at__isnull=False, outcome=outcome).first()
    return None


def eligible(envelope):
    receipt = rbac.scope_notification_policy(AuditLog.objects.all(),
        makerspace_id=envelope.makerspace_id).filter(pk=envelope.source_id).first()
    if not receipt or str(receipt.event_uuid) != envelope.revision:
        return False
    subject = current_subject(receipt, envelope.event)
    if subject is None:
        return False
    if envelope.event == "return_due_changed":
        return (envelope.audience == "requester" and subject.requester_id == envelope.recipient_id
                and not subject.anonymous_idempotency_key_fingerprint)
    return envelope.audience == "staff" or (
        envelope.audience == "requester" and subject.requester_id == envelope.recipient_id
    )


def register():
    register_source(SOURCE, NotificationSource(eligible, render))
    from .notification_outcome_contact import register as register_contact
    register_contact()
