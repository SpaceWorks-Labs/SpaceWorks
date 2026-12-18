from datetime import timedelta

import pytest
from django.core import mail
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.hosting_requests import retention, tokens
from apps.hosting_requests.models import HostingRequest
from tests.hosting_requests.conftest import managed  # noqa: F401
from tests.hosting_requests.helpers import OPEN, anonymous, invited_row, last_token, public_row, space
from tests.tenant_migration.source_gate_helpers import close_gate, make_actor

pytestmark = [pytest.mark.django_db, pytest.mark.usefixtures("managed")]
RESEND = "/api/v1/public/hosting/requests/resend-confirmation"


def test_expired_confirmation_rotates_and_emails_only_the_original_address(django_capture_on_commit_callbacks):
    row, raw = public_row(status="pending_verification", verification_expires_at=timezone.now() - timedelta(hours=1))
    client = anonymous()
    before = client.post(OPEN, {"token": raw}, format="json")
    assert (before.status_code, before.data["code"]) == (404, "not_found")
    assert retention.sweep()["deleted"] == 0

    with django_capture_on_commit_callbacks(execute=True):
        response = client.post(RESEND, {"token": raw, "applicant_email": "other@example.test"}, format="json")
        replay = client.post(RESEND, {"token": raw}, format="json")
        missing = client.post(RESEND, {"token": "x" * 43}, format="json")
    assert (response.status_code, response.data, response["Cache-Control"]) == (
        202, {"detail": "If this link can be renewed, check your email for a fresh confirmation link."}, "no-store",
    )
    assert (replay.status_code, replay.data) == (missing.status_code, missing.data) == (202, response.data)
    assert len(mail.outbox) == 1 and mail.outbox[0].to == [row.applicant_email]
    fresh = last_token()
    assert fresh != raw and fresh not in str(response.data)
    row.refresh_from_db()
    assert row.access_token_digest == tokens.digest(fresh)
    assert row.status == "pending_verification"
    assert AuditLog.objects.get(action="hosting_request.link_resent", target_id=str(row.pk)).actor_id is None
    old = client.post(OPEN, {"token": raw}, format="json")
    assert (old.status_code, old.data["code"]) == (404, "not_found")
    confirmed = client.post(OPEN, {"token": fresh}, format="json")
    assert (confirmed.status_code, confirmed.data.get("code"), confirmed.data["status"]) == (200, None, "submitted")
    assert HostingRequest.objects.count() == 1


@pytest.mark.parametrize("hours_since_expiry", [-1, 8 * 24])
def test_resend_preserves_fresh_links_and_cannot_revive_old_requests(
    hours_since_expiry, django_capture_on_commit_callbacks,
):
    row, raw = public_row(
        status="pending_verification", verification_expires_at=timezone.now() - timedelta(hours=hours_since_expiry),
    )
    with django_capture_on_commit_callbacks(execute=True):
        response = anonymous().post(RESEND, {"token": raw}, format="json")
    assert (response.status_code, response.data.get("code")) == (202, None)
    row.refresh_from_db()
    assert row.access_token_digest == tokens.digest(raw)
    assert not AuditLog.objects.filter(action="hosting_request.link_resent", target_id=str(row.pk)).exists()
    assert not mail.outbox


def test_an_invited_applicant_can_recover_confirmation_after_the_invitation_expires(django_capture_on_commit_callbacks):
    raw, digest = tokens.mint()
    now = timezone.now()
    row, _ = invited_row(
        makerspace=space("lim-h1-inviter"), status="pending_verification",
        invite_expires_at=now - timedelta(hours=2), verification_expires_at=now - timedelta(hours=1),
        access_token_digest=digest,
    )
    with django_capture_on_commit_callbacks(execute=True):
        response = anonymous().post(RESEND, {"token": raw}, format="json")
    assert (response.status_code, response.data.get("code")) == (202, None)
    assert mail.outbox[-1].to == [row.applicant_email]
    assert AuditLog.objects.get(action="hosting_request.link_resent", target_id=str(row.pk)).actor_id is None
    confirmed = anonymous().post(OPEN, {"token": last_token()}, format="json")
    assert (confirmed.status_code, confirmed.data.get("code"), confirmed.data["status"]) == (200, None, "submitted")


def test_frozen_inviter_resend_acknowledges_without_rotating_or_emailing(django_capture_on_commit_callbacks):
    inviter = space("frozen-hosting-inviter")
    raw, digest = tokens.mint()
    now = timezone.now()
    row, _ = invited_row(
        makerspace=inviter, status="pending_verification", invite_expires_at=now - timedelta(hours=2),
        verification_expires_at=now - timedelta(hours=1), access_token_digest=digest,
    )
    close_gate(inviter, make_actor())
    client = anonymous()
    with django_capture_on_commit_callbacks(execute=True):
        refused = client.post(RESEND, {"token": raw}, format="json")
        unknown = client.post(RESEND, {"token": "x" * 43}, format="json")

    assert (refused.status_code, refused.data.get("code"), refused.data) == (202, None, unknown.data)
    assert (unknown.status_code, unknown.data.get("code")) == (202, None)
    row.refresh_from_db()
    assert (row.access_token_digest, row.verification_expires_at) == (digest, now - timedelta(hours=1))
    assert not AuditLog.objects.filter(action="hosting_request.link_resent", target_id=str(row.pk)).exists()
    assert not mail.outbox
