"""Receipt-backed platform governance mail; no tenant gate or credentials bypass.

The owning transition already wrote its audit receipt. Queueing, replay and retry
use that receipt, never a captured mailbox, private reason or rendered body.
"""
import logging

from django.db import transaction
from django.db.models import Q
from django.utils.translation import gettext

from apps.accounts.models import User
from apps.accounts.platform_authority import is_platform_superadmin
from apps.audit.models import AuditLog

SOURCE = "platform.governance"
CONTROL_ACTIONS = {"space_control_" + event: "space_control." + action for event, action in (
    ("suspended", "suspended"), ("unsuspended", "unsuspended"),
    ("read_only", "read_only_enabled"), ("read_only_lifted", "read_only_lifted"))}
REVIEW_ACTIONS = {"organization_review_" + kind: "organization.review_" + kind for kind in (
    "submitted", "approved", "declined", "changes_requested", "suspended", "reactivated")}
ACTIONS = {**CONTROL_ACTIONS, **REVIEW_ACTIONS}
logger = logging.getLogger(__name__)


def _users(receipt, event):
    if event in CONTROL_ACTIONS:
        from apps.space_controls.notifications import manager_rows
        return [row.user for row in manager_rows(receipt.makerspace_id)]
    if event == "organization_review_submitted":
        return [user for user in User.objects.filter(Q(is_superuser=True) | Q(role="superadmin"))
                if is_platform_superadmin(user)]
    from apps.organizations.models import Organization
    org = Organization.objects.select_related("created_by").filter(pk=receipt.target_id).first()
    user = org.created_by if org else None
    return [user] if user and user.is_active and user.access_status == "active" and not (
        user.is_tenant_dump_stub or user.retired_at or user.merged_into_id) else []


def queue(target, event):
    """A failed notice cannot poison the state-changing transaction's savepoint."""
    try:
        with transaction.atomic():
            receipt = AuditLog.objects.filter(action=ACTIONS[event], target_type=target._meta.label_lower,
                target_id=str(target.pk)).order_by("-pk").first()
            if receipt is None:
                return
            from .platform_mail_intents import queue as queue_mail
            for user in _users(receipt, event):
                queue_mail(receipt, user, source_kind=SOURCE, stream="governance", event=event)
    except Exception as exc:
        logger.warning("governance_notice_queue_failed", extra={"event": event, "failure_type": type(exc).__name__})


def _default(receipt, event):
    if event in CONTROL_ACTIONS:
        from apps.makerspaces.models import Makerspace
        from apps.space_controls.models import SpaceControlState
        from apps.space_controls.notifications import MESSAGES
        space = Makerspace.objects.filter(pk=receipt.makerspace_id).first()
        if not space or receipt.target_type != "makerspaces.makerspace" or receipt.target_id != str(space.pk):
            return None
        state = SpaceControlState.objects.filter(makerspace=space).first()
        kind = event.removeprefix("space_control_")
        subject, body = MESSAGES[kind]
        values = {"name": space.name, "reason": state.read_only_reason if state and kind == "read_only" else ""}
        return space, gettext(subject).format(**values), gettext(body).format(**values)
    from apps.organizations.models import Organization, OrganizationReview
    if receipt.target_type != "organizations.organization" or receipt.makerspace_id is not None:
        return None
    org = Organization.objects.filter(pk=receipt.target_id).first()
    if org is None:
        return None
    if event == "organization_review_submitted":
        return None, gettext("New organization to review"), gettext('The organization "{name}" is waiting for review.').format(name=org.name)
    subjects = {"approved": gettext("Your organization was approved"), "declined": gettext("Your organization was not approved"),
        "changes_requested": gettext("Changes requested for your organization"), "suspended": gettext("Your organization was suspended"),
        "reactivated": gettext("Your organization was reactivated")}
    kind = event.removeprefix("organization_review_")
    review = OrganizationReview.objects.filter(organization=org).order_by("-pk").first()
    if review is None or review.action != kind:
        return None
    subject = subjects[kind]
    body = gettext('Update on the organization "{name}": {subject}.').format(name=org.name, subject=subject)
    if review.reason:
        body += "\n\n" + gettext("Reason: {reason}").format(reason=review.reason)
    return None, subject, body


def prepare(log):
    if log.stream != "governance" or log.event not in ACTIONS or log.makerspace_id is not None:
        return False
    receipt = AuditLog.objects.filter(pk=log.source_id, action=ACTIONS[log.event]).first()
    if receipt is None:
        return False
    group = CONTROL_ACTIONS if log.event in CONTROL_ACTIONS else REVIEW_ACTIONS
    latest = AuditLog.objects.filter(target_type=receipt.target_type, target_id=receipt.target_id,
        makerspace_id=receipt.makerspace_id, action__in=group.values()).order_by("-pk").first()
    if not latest or latest.pk != receipt.pk:
        return False
    user = next((user for user in _users(receipt, log.event) if user.pk == log.recipient_id), None)
    if user is None or not user.email:
        return False
    from .email_preferences import suppressed
    if suppressed(None, user.email) or receipt.makerspace_id and suppressed(receipt.makerspace, user.email):
        return False
    from config.locale_resolution import override_for
    from .operational_notice_settings import render_governance
    from .delivery_content import render
    with override_for(user=user, makerspace=receipt.makerspace):
        default = _default(receipt, log.event)
        if default is None:
            return False
        space, subject, body = default
        message = render_governance(log.event, subject=subject, body=body, makerspace_name=space.name if space else "")
        render(log, to_email=user.email, subject=message["subject"], text_body=message["text"])
    return True


def register():
    from .delivery_sources import DeliverySource, register as register_mail
    register_mail(SOURCE, DeliverySource(prepare, digestible=False))
