"""Manual deadline changes and liability triage; no broad standing exception."""
from zoneinfo import ZoneInfo
from django.utils.translation import gettext
from django.utils.dateparse import parse_datetime
from apps.accounts import rbac
from apps.audit.models import AuditLog
from apps.integrations.notification_sources import NotificationSource, register_source
from apps.integrations.notification_catalog_outcomes import render
from .models import HardwareRequest, PublicProblemReport
from .notifications_p2 import fanout, safe_adapter

SOURCE = "hardware.outcome"


def _date(value, space):
    if not value:
        return gettext("No deadline")
    return parse_datetime(value).astimezone(ZoneInfo(space.timezone)).strftime("%Y-%m-%d %H:%M %Z")


@safe_adapter
def due_changed(row, receipt):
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


def eligible(envelope):
    receipt = rbac.scope_notification_policy(AuditLog.objects.all(),
        makerspace_id=envelope.makerspace_id).filter(pk=envelope.source_id).first()
    if not receipt or str(receipt.event_uuid) != envelope.revision:
        return False
    action = rbac.Action.ACCEPT_REQUEST if envelope.event == "return_due_changed" else rbac.Action.EDIT_INVENTORY
    if not receipt.actor or not rbac.can(receipt.actor, action, envelope.makerspace_id):
        return False
    if envelope.event == "return_due_changed":
        if receipt.action != "request.return_due_updated" or receipt.target_type != "hardware_requests.hardwarerequest":
            return False
        row = rbac.scope_notification_policy(HardwareRequest.objects.all(),
            makerspace_id=envelope.makerspace_id).filter(pk=receipt.target_id).first()
        valid = (row and row.status in {"accepted", "issued", "partially_returned"}
            and (row.return_due_at.isoformat() if row.return_due_at else None) == receipt.meta.get("return_due_at"))
        # A later deadline edit invalidates the old notice even if the date returns.
        latest = rbac.scope_notification_policy(AuditLog.objects.all(), makerspace_id=envelope.makerspace_id).filter(target_type=receipt.target_type,
            target_id=receipt.target_id, action=receipt.action).order_by("-pk").first()
        return bool(valid and latest.pk == receipt.pk and envelope.audience == "requester"
                    and row.requester_id == envelope.recipient_id and not row.anonymous_idempotency_key_fingerprint)
    if envelope.event != "problem_report_triaged" or receipt.action != "problem_report.triaged":
        return False
    report = rbac.scope_notification_policy(PublicProblemReport.objects.all(),
        makerspace_id=envelope.makerspace_id).filter(pk=receipt.target_id, resolved_at__isnull=False,
        outcome=receipt.meta.get("outcome")).first()
    return bool(report and report.outcome in {"damaged", "missing", "needs_fix"}
        and (envelope.audience == "staff" or report.requester_id == envelope.recipient_id))


def register():
    register_source(SOURCE, NotificationSource(eligible, render))
    from .notification_outcome_contact import register as register_contact
    register_contact()
