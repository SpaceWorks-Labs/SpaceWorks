"""Invitation proof expiry, attempt ceilings and replay keep one person and staff track."""
from datetime import timedelta

import pytest
from django.core.cache import cache
from django.utils import timezone

from apps.accounts import login_codes
from apps.accounts.models import EmailVerificationChallenge, StaffInvitation, User
from apps.accounts.services_staff_invitations import issue
from apps.accounts.staff_invitation_acceptance import PURPOSE
from apps.audit.models import AuditLog
from apps.makerspaces.models import MakerspaceMembership
from tests.accounts.account_factories import make_staff
from tests.modules.switch_matrix_helpers import MODULE_KEYS, live_space
from tests.notifications.test_object_switches_cx11b_p2 import personal_client
from tests.modules.test_switch_matrix_objects_rest_support import no_domain_writes

pytestmark = [pytest.mark.django_db, pytest.mark.area_auth, pytest.mark.area_member_accounts]
URL = "/api/v1/auth/staff-invitations/accept"


def setup(native):
    space = live_space("wp4-invitation", MODULE_KEYS)
    space.enabled_features = [key for key in space.enabled_features if key != "membership.staff_cards_auto_issue"]
    space.save(update_fields=["enabled_features"])
    actor = make_staff(space, username="wp4-inviter", access_status="active")
    person = User.objects.create_user(username="wp4-invitee", email="wp4@example.test", access_status="active")
    row, raw = issue(actor, space.pk, email=person.email, roles=["event_manager"])
    client = personal_client(person, space, native)
    if native:
        # Acceptance precedes any local membership; the account owns the emailed proof.
        client._credentials.pop("HTTP_X_MAKERSPACE_ID")
    now = timezone.now()
    proof = EmailVerificationChallenge.objects.create(user=person, email=f"staff-invite:{row.pk}",
        code_digest=login_codes.digest("123456", PURPOSE, f"{row.pk}:{person.pk}"),
        expires_at=now + timedelta(minutes=10), last_sent_at=now)
    return space, person, row, proof, client, {"token": raw, "makerspace_slug": space.slug, "code": "123456"}


@pytest.mark.parametrize("native", [False, True], ids=["browser", "native"])
@pytest.mark.parametrize("boundary", ["expired", "exact_deadline", "attempts_exhausted"])
def test_expired_or_exhausted_code_never_grants_a_role_and_commits_exact_failure(native, boundary, monkeypatch):
    space, person, invite, proof, client, body = setup(native)
    now = timezone.now()
    if boundary == "attempts_exhausted":
        EmailVerificationChallenge.objects.filter(pk=proof.pk).update(failed_attempts=5)
    else:
        EmailVerificationChallenge.objects.filter(pk=proof.pk).update(
            expires_at=now - timedelta(microseconds=1) if boundary == "expired" else now)
    monkeypatch.setattr(timezone, "now", lambda: now)
    people = list(User.objects.order_by("pk").values())
    audits = AuditLog.objects.count()
    response = client.post(URL, body, format="json")
    assert response.status_code == 400
    assert response.data["code"] == "proof_failed"
    invite.refresh_from_db()
    proof.refresh_from_db()
    assert (invite.failed_attempts, invite.accepted_at, invite.accepted_by_id) == (1, None, None)
    assert (proof.failed_attempts, proof.consumed_at) == (5 if boundary == "attempts_exhausted" else 0, None)
    assert MakerspaceMembership.staff_tracks.filter(makerspace=space, user=person).count() == 0
    assert list(User.objects.order_by("pk").values()) == people
    assert AuditLog.objects.filter(action="staff_invitation.accept_failed", target_id=str(invite.pk)).count() == 1
    assert AuditLog.objects.count() == audits + 1


@pytest.mark.parametrize("native", [False, True], ids=["browser", "native"])
@pytest.mark.parametrize("state", ["expired", "exact_deadline", "revoked", "used", "attempts_exhausted"])
def test_closed_invitation_refuses_before_touching_proof_or_authority(native, state, monkeypatch):
    space, person, invite, proof, client, body = setup(native)
    now = timezone.now()
    changes = ({"expires_at": now - timedelta(microseconds=1)} if state == "expired" else
               {"expires_at": now} if state == "exact_deadline" else
               {"failed_attempts": 5} if state == "attempts_exhausted" else
               {"revoked_at" if state == "revoked" else "accepted_at": now})
    StaffInvitation.objects.filter(pk=invite.pk).update(**changes)
    monkeypatch.setattr(timezone, "now", lambda: now)
    before = (list(StaffInvitation.objects.values()), list(EmailVerificationChallenge.objects.values()),
              list(MakerspaceMembership.staff_tracks.values()), AuditLog.objects.count())
    with no_domain_writes():
        response = client.post(URL, body, format="json")
    assert response.status_code == 400
    assert response.data["code"] == "invalid"
    assert (list(StaffInvitation.objects.values()), list(EmailVerificationChallenge.objects.values()),
            list(MakerspaceMembership.staff_tracks.values()), AuditLog.objects.count()) == before


@pytest.mark.parametrize("native", [False, True], ids=["browser", "native"])
def test_successful_invitation_consumes_one_proof_and_replay_cannot_regrant(native):
    space, person, invite, proof, client, body = setup(native)
    count = User.objects.count()
    result = client.post(URL, body, format="json")
    assert result.status_code == 200
    assert result.data["challenge_required"] is False
    assert result.data["makerspace"]["id"] == space.pk
    invite.refresh_from_db()
    proof.refresh_from_db()
    assert invite.accepted_by_id == person.pk and invite.accepted_at is not None
    assert proof.consumed_at is not None
    row = MakerspaceMembership.staff_tracks.get(makerspace=space, user=person)
    assert (row.assigned_role.slug, row.status, row.track) == ("event_manager", "active", "staff")
    before = (list(StaffInvitation.objects.values()), list(EmailVerificationChallenge.objects.values()),
              list(MakerspaceMembership.staff_tracks.values()), AuditLog.objects.count())
    cache.clear()
    with no_domain_writes():
        repeated = client.post(URL, body, format="json")
    assert repeated.status_code == 400
    assert repeated.data["code"] == "invalid"
    assert (list(StaffInvitation.objects.values()), list(EmailVerificationChallenge.objects.values()),
            list(MakerspaceMembership.staff_tracks.values()), AuditLog.objects.count()) == before
    assert AuditLog.objects.filter(action="staff_invitation.accepted", target_id=str(invite.pk)).count() == 1
    assert AuditLog.objects.filter(action="staff_role.granted", target_id=str(person.pk),
                                   meta__membership_id=row.pk).count() == 1
    assert User.objects.count() == count
    person.refresh_from_db()
    assert person.email_verified_at is None
