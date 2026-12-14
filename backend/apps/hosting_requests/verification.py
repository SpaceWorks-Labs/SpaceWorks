"""Rotate applicant links and recover expired confirmations within a bounded window."""

from datetime import timedelta

from django.db import transaction
from django.http import Http404
from django.utils import timezone

from apps.audit import services as audit
from apps.hosting_requests import notifications, tokens
from apps.hosting_requests.models import HostingRequest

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
    row = HostingRequest.objects.select_for_update().filter(
        access_token_digest=digest, status=HostingRequest.Status.PENDING_VERIFICATION,
        redacted_at__isnull=True, verification_expires_at__isnull=False,
    ).first()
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
