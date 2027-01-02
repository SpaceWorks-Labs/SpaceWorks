"""Rotate applicant links and recover expired confirmations within a bounded window."""

from datetime import timedelta

from django.db import transaction
from django.http import Http404
from django.utils import timezone
from django.utils.translation import gettext
from rest_framework.exceptions import NotFound

from apps.audit import services as audit
from apps.audit.models import AuditLog
from apps.core.lock_order import lock_audited_rows
from apps.hosting_requests import notifications, tokens
from apps.hosting_requests.exceptions import HostingRequestConflict
from apps.hosting_requests.models import HostingRequest
from apps.tenant_migration.gate_errors import SourceMigrationGateClosed, SourceMigrationGateUnavailable

VERIFICATION_TTL = timedelta(hours=48)
RECOVERY_WINDOW = timedelta(days=7)
RESEND_PAUSE = timedelta(seconds=60)
NOT_SENT = ("failed", "skipped")  # EmailLog.Status: refused by the mail server, or email is switched off


def rotate_access_token(row, now):
    raw, row.access_token_digest = tokens.mint()
    row.verification_expires_at = now + VERIFICATION_TTL
    return raw


def refuse_quick_repeat(row):
    """Each new link mails the applicant and ends the one before, so a double press would kill a link just sent.

    The caller holds the row lock, so two presses at once are read one after the other. A link whose own mail did not
    leave blocks nothing. An older failed mail does not count: the newest one may still be on its way."""
    asked_at = AuditLog.objects.filter(
        action="hosting_request.link_resent", target_type=row._meta.label_lower, target_id=str(row.pk),
        created_at__gt=timezone.now() - RESEND_PAUSE).order_by("-created_at").values_list("created_at", flat=True).first()
    if asked_at is None:
        return
    delivery = notifications.link_mails(row).filter(created_at__gte=asked_at).values_list("status", flat=True).first()
    if delivery in NOT_SENT:
        return
    raise HostingRequestConflict(
        gettext("A new link was sent less than a minute ago. Wait a minute before sending another."), "link_just_sent")


@transaction.atomic
def resend_expired_confirmation(raw_token):
    try:
        digest = tokens.digest(raw_token)
    except Http404:
        return
    rows = HostingRequest.objects.filter(
        access_token_digest=digest, status=HostingRequest.Status.PENDING_VERIFICATION,
        redacted_at__isnull=True, verification_expires_at__isnull=False,
    )
    try:
        row = lock_audited_rows(rows, role="write", tenant_field="inviter_makerspace_id").first()
    except (NotFound, SourceMigrationGateClosed, SourceMigrationGateUnavailable):
        # A refused tenant write gets the same public acknowledgement as an unknown token.
        return
    if row is None or not row.applicant_email:
        return
    now = timezone.now()
    origin = row.created_at if row.source == HostingRequest.Source.PUBLIC else row.invite_expires_at
    if origin is None:
        return
    deadline = origin + VERIFICATION_TTL + RECOVERY_WINDOW
    if not (now - RECOVERY_WINDOW < row.verification_expires_at <= now < deadline):
        return
    raw = rotate_access_token(row, now)
    row.save(update_fields=["access_token_digest", "verification_expires_at", "updated_at"])
    audit.record(None, "hosting_request.link_resent", target=row, meta={"status": row.status})
    notifications.schedule_verify(row, raw)
