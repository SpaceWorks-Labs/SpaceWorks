"""Rotate applicant links and recover expired confirmations within a bounded window."""

from datetime import timedelta

from django.db import transaction
from django.http import Http404
from django.utils import timezone
from rest_framework.exceptions import NotFound

from apps.audit import services as audit
from apps.core.lock_order import lock_audited_rows
from apps.hosting_requests import notifications, tokens
from apps.hosting_requests.models import HostingRequest
from apps.tenant_migration.gate_errors import SourceMigrationGateClosed, SourceMigrationGateUnavailable

VERIFICATION_TTL = timedelta(hours=48)
RECOVERY_WINDOW = timedelta(days=7)


def rotate_access_token(row, now):
    raw, row.access_token_digest = tokens.mint()
    row.verification_expires_at = now + VERIFICATION_TTL
    return raw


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
