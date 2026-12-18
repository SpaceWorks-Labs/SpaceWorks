"""Platform announcements: a banner and an optional email to Space Managers (#185 item 6).

The banner shows to the staff of every targeted space (and to its members when
``show_to_members``) between ``starts_at`` and ``ends_at``; the superadmin sees every live
one. The email goes once, at ``starts_at``, to the active Space Managers of the targeted
servable spaces, as platform mail. Creation and cancellation are superadmin-only and
audited at platform level (no tenant: one announcement can target every space).
"""

import logging
from datetime import timedelta

from django.utils.translation import gettext

from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from apps.accounts.models import User
from apps.audit import services as audit
from apps.core.lock_order import lock_makerspaces
from apps.hardware_requests.submission_idempotency import IdempotencyKeyReused
from apps.makerspaces.lifecycle_authority import require_platform_superadmin
from apps.makerspaces.models import Makerspace
from apps.makerspaces.servability import servable_queryset

from .errors import SpaceControlConflict
from .models import PlatformAnnouncement, PlatformAnnouncementTarget

logger = logging.getLogger(__name__)
A = PlatformAnnouncement


def status(row, now=None):
    now = now or timezone.now()
    if row.cancelled_at is not None:
        return "cancelled"
    if row.starts_at > now:
        return "scheduled"
    if row.ends_at is not None and row.ends_at <= now:
        return "ended"
    return "live"


def live_q(now):
    return Q(cancelled_at__isnull=True, starts_at__lte=now) & (Q(ends_at__isnull=True) | Q(ends_at__gt=now))


def create(actor, data, *, submission=None):
    require_platform_superadmin(actor)
    ids = sorted(set(data.get("makerspace_ids") or []))
    selected = data["audience"] == A.Audience.SELECTED_SPACES
    if selected and not ids:
        raise ValidationError({"makerspace_ids": gettext("Choose at least one space.")})
    with transaction.atomic():
        lock_makerspaces(ids if selected else (), role="lock_only")
        if submission is not None:
            locked_actor = User.objects.select_for_update(no_key=True).get(pk=actor.pk)
            require_platform_superadmin(locked_actor)
            prior = A.objects.filter(created_by=actor, submission_key=submission.key).first()
            if prior is not None:
                if prior.submission_payload != submission.payload:
                    raise IdempotencyKeyReused()
                return prior
        spaces = list(Makerspace.objects.filter(pk__in=ids)) if selected else []
        if len(spaces) != len(ids if selected else []):
            raise ValidationError({"makerspace_ids": gettext("Choose existing spaces.")})
        starts_at = data.get("starts_at") or timezone.now()
        if data.get("ends_at") is not None and data["ends_at"] <= starts_at:
            raise ValidationError({"ends_at": gettext("End after the start.")})
        row = A.objects.create(
            title=data["title"], body=data["body"], severity=data["severity"], audience=data["audience"],
            starts_at=starts_at, ends_at=data.get("ends_at"),
            send_email=data.get("send_email", False), show_to_members=data.get("show_to_members", False),
            created_by=actor, submission_key=submission.key if submission else "",
            submission_payload=submission.payload if submission else "",
        )
        PlatformAnnouncementTarget.objects.bulk_create(
            [PlatformAnnouncementTarget(announcement=row, makerspace=space) for space in spaces])
        audit.record(actor, "space_control.announcement_created", makerspace=None, target=row, meta={
            "severity": row.severity, "audience": row.audience, "space_count": len(spaces),
            "send_email": row.send_email, "show_to_members": row.show_to_members,
        })
    return row


def cancel(actor, announcement_id):
    require_platform_superadmin(actor)
    with transaction.atomic():
        row = A.objects.select_for_update().get(pk=announcement_id)
        if row.cancelled_at is not None:
            raise SpaceControlConflict("announcement_cancelled", gettext("This announcement is already cancelled."))
        row.cancelled_at, row.cancelled_by = timezone.now(), actor
        row.save(update_fields=["cancelled_at", "cancelled_by"])
        audit.record(actor, "space_control.announcement_cancelled", makerspace=None, target=row, meta={})
    return row


def target_space_ids(row):
    """Servable spaces the announcement reaches (never archived or paused ones)."""
    spaces = servable_queryset()
    if row.audience == A.Audience.SELECTED_SPACES:
        spaces = spaces.filter(pk__in=row.targets.values("makerspace_id"))
    return list(spaces.values_list("pk", flat=True))


def _recipients(row):
    from .notifications import manager_rows

    emails = {}
    for space_id in target_space_ids(row):
        for membership in manager_rows(space_id):
            address = (membership.user.email or "").strip()
            if address:
                emails.setdefault(address.casefold(), (str(membership.user_id), address))
    return dict(emails.values())


def _deliver(row, user_id, email):
    from apps.integrations.dispatch import dispatch_email

    try:
        log = dispatch_email(
            to_email=email, subject=gettext("Space Works: {title}").format(title=row.title), text_body=row.body,
            makerspace=None, connection="platform", stream="governance",
            event="platform_announcement", audience="space_manager",
            persist_body=False, sync=True, recipient_id=int(user_id),
        )
        status = log.status
        if status in ("sent", "failed", "skipped"):
            return status
        return log.pk if status in ("pending", "sending") else "failed"
    except Exception:
        logger.warning("platform_announcement_mail_failed", extra={"announcement_id": row.pk, "recipient_id": user_id})
        return "failed"


def _resolve_pending(deliveries, now):
    from apps.integrations.models import EmailLog

    pending = {user_id: value for user_id, value in deliveries.items() if isinstance(value, int)}
    if pending:
        logs = {row.pk: row for row in EmailLog.objects.filter(pk__in=pending.values()).only("status", "created_at")}
        for user_id, log_id in pending.items():
            row = logs.get(log_id)
            if row is None:
                deliveries[user_id] = "failed"
            elif row.status in ("sent", "failed", "skipped"):
                deliveries[user_id] = row.status
            elif row.created_at <= now - timedelta(minutes=20):
                deliveries[user_id] = "failed"


def _save_delivery_state(row, deliveries, now):
    pending = any(isinstance(value, int) for value in deliveries.values())
    row.email_deliveries = deliveries
    row.email_pending = pending
    row.email_recipient_count = sum(value == "sent" for value in deliveries.values())
    row.email_failed_count = sum(value == "failed" for value in deliveries.values())
    if row.email_recipient_count and row.email_sent_at is None:
        row.email_sent_at = now
    row.email_retry_requested = False
    if not pending and not row.email_recipient_count and not row.email_failed_count:
        row.email_skipped_at = now
    elif row.email_skipped_at:
        row.email_skipped_at = None
    row.save(update_fields=["email_deliveries", "email_pending", "email_recipient_count", "email_failed_count",
                            "email_retry_requested", "email_sent_at", "email_skipped_at"])
    audit.record(None, "space_control.announcement_emailed", makerspace=None, target=row, meta={
        "recipient_count": row.email_recipient_count, "failed_count": row.email_failed_count,
        "skipped_count": sum(value == "skipped" for value in deliveries.values()), "pending": pending,
    })


@transaction.atomic
def _send_due_row(pk, now):
    row = A.objects.select_for_update(skip_locked=True).filter(pk=pk).first()
    if row is None:
        return False
    first_attempt = not (row.email_sent_at or row.email_skipped_at or row.email_failed_count or row.email_pending)
    deliveries = dict(row.email_deliveries)
    _resolve_pending(deliveries, now)
    if not (first_attempt or row.email_retry_requested):
        if deliveries != row.email_deliveries:
            _save_delivery_state(row, deliveries, now)
        return False
    if status(row, now) != "live":
        row.email_skipped_at, row.email_retry_requested = now, False
        row.save(update_fields=["email_skipped_at", "email_retry_requested"])
        audit.record(None, "space_control.announcement_email_skipped", makerspace=None, target=row,
                     meta={"reason": status(row, now)})
        return False
    recipients = _recipients(row)
    if row.email_retry_requested:
        recipients = {user_id: recipients.get(user_id) for user_id, state in deliveries.items() if state == "failed"}
    for user_id, address in recipients.items():
        deliveries[user_id] = _deliver(row, user_id, address) if address else "skipped"
    _save_delivery_state(row, deliveries, now)
    return True


def send_due_emails(now=None):
    """Deliver due announcements and reconcile any transient outbox outcomes."""
    now = now or timezone.now()
    due = A.objects.filter(send_email=True, starts_at__lte=now).filter(
        Q(email_sent_at__isnull=True, email_skipped_at__isnull=True, email_pending=False, email_failed_count=0)
        | Q(email_retry_requested=True))
    pending = A.objects.filter(email_pending=True, email_retry_requested=False)
    sent = sum(_send_due_row(pk, now) for pk in list(due.order_by("starts_at", "pk").values_list("pk", flat=True)[:20]))
    for pk in list(pending.order_by("pk").values_list("pk", flat=True)[:20]):
        _send_due_row(pk, now)
    return {"announcements": sent}


@transaction.atomic
def retry_email(actor, announcement_id):
    require_platform_superadmin(actor)
    from django.shortcuts import get_object_or_404

    row = get_object_or_404(A.objects.select_for_update(), pk=announcement_id)
    if status(row) != "live" or not row.send_email or not row.email_failed_count:
        raise SpaceControlConflict("announcement_email_retry_unavailable", gettext("No announcement email can be retried."))
    if not row.email_retry_requested:
        row.email_retry_requested = True
        row.save(update_fields=["email_retry_requested"])
        audit.record(actor, "space_control.announcement_email_retry_requested", makerspace=None, target=row,
                     meta={"failed_count": row.email_failed_count})
    return row
