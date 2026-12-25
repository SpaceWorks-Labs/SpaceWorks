"""PostgreSQL: the undo link of a changed address against what whoever holds the account can do meanwhile."""

from datetime import timedelta
from uuid import uuid4

import pytest
from django.db import connection, transaction
from django.utils import timezone

from apps.accounts import account_deletion
from apps.accounts.account_merge_shell import shell
from apps.accounts.mfa_crypto import totp
from apps.accounts.models import SecurityAlert, StaffInvitation, User
from apps.audit.models import AuditLog
from apps.makerspaces.secrets import encrypt_value
from tests.accounts.account_factories import grant_staff_role
from tests.accounts.login_risk_helpers import mail, person  # noqa: F401
from tests.accounts.merge_helpers import PASSWORD as MERGE_PASSWORD
from tests.accounts.merge_helpers import (  # noqa: F401
    client_for, converted, keys_and_clean_cache, outbox, start, url,
)
from tests.accounts.mfa_helpers import enrolled
from tests.accounts.test_email_change_2263 import _change, _not_me, _token
from tests.accounts.test_email_change_undo_2307 import _notices, _undo_preview
from tests.accounts.test_support_m1d import PASSWORD as DELETION_PASSWORD
from tests.accounts.test_support_m1d import proven

pytestmark = pytest.mark.django_db


@pytest.fixture
def resets(monkeypatch):
    asked = []
    monkeypatch.setattr("apps.accounts.services_password_reset.request_password_reset",
                        lambda email, **kw: asked.append(email))
    return asked


def _delete(user, capture):
    user.refresh_from_db()
    user.set_password(DELETION_PASSWORD)  # what ``proven`` confirms with
    user.save(update_fields=["password"])
    with capture(execute=True):
        account_deletion.request_deletion(proven(user))
    user.refresh_from_db()
    assert user.deletion_requested_at and not user.is_active


@pytest.mark.parametrize("password_on", [True, False])
def test_deletion_leaves_the_undo_link_and_it_asks_for_the_restore_mail(
        mail, resets, django_capture_on_commit_callbacks, monkeypatch, password_on):  # noqa: F811
    from apps.accounts import security_sign_in_link
    from apps.accounts.address_ownership import confirmed_address

    monkeypatch.setattr(security_sign_in_link, "needed", lambda user, found: not password_on)
    user = person("rules-deleted")
    old = user.email
    _change(user, mail, django_capture_on_commit_callbacks)
    token = _token(mail, "security_email_changed")
    _delete(user, django_capture_on_commit_callbacks)
    notes = [m for m in _notices(mail) if "about to be deleted" in m["subject"]]
    assert sorted(m["to_email"] for m in notes) == sorted([old, user.email])
    assert all("http" not in m["text_body"] for m in notes)
    assert user.deletion_purge_after >= SecurityAlert.objects.get(user=user, previous_email=old).expires_at
    planned = _undo_preview(token)
    assert planned["deletion_pending"] is True and planned["sign_in_link"] is False
    used = _not_me(token, django_capture_on_commit_callbacks).data
    assert used["email_restored"] is True and used["deletion_pending"] is True, used
    assert used["password_reset_requested"] is True and used["sign_in_link"] is None and resets == [old]
    user.refresh_from_db()
    assert user.email == old and user.deletion_requested_at and confirmed_address(user) == old


def test_deletion_leaves_an_ordinary_alert_that_takes_back_a_new_provider(
        mail, resets, settings, django_capture_on_commit_callbacks):  # noqa: F811
    from apps.accounts import security_alerts
    from apps.accounts.models_social import SocialIdentity

    settings.ACCOUNT_DELETION_RETENTION_DAYS = 1
    user = person("rules-plain")
    SocialIdentity.objects.create(user=user, provider="google", provider_sub="rules-added")
    with django_capture_on_commit_callbacks(execute=True):
        security_alerts.signin_method_linked(user)
    token = _token(mail, "security_mfa_changed")
    gone = SecurityAlert.objects.create(user=user, kind="new_device", nonce_digest="g" * 64,
                                        sent_at=timezone.now() - timedelta(days=30), expires_at=timezone.now() - timedelta(days=1))
    _delete(user, django_capture_on_commit_callbacks)
    alert = SecurityAlert.objects.get(user=user)
    assert alert.pk != gone.pk and user.deletion_purge_after >= alert.expires_at
    (note,) = _notices(mail)
    assert note["to_email"] == user.email and "Forgot password?" in note["text_body"] and "http" not in note["text_body"]
    used = _not_me(token, django_capture_on_commit_callbacks).data
    assert used["deletion_pending"] is True and used["password_reset_requested"] is True, used
    assert used["removed"]["providers"] == ["google"] and resets == [user.email]
    assert not SocialIdentity.objects.filter(user=user).exists()


@pytest.mark.parametrize("case", ["one hour", "ninety days", "not pending"])
def test_using_the_link_keeps_the_account_until_the_restore_mail_has_run_out(
        mail, resets, django_capture_on_commit_callbacks, monkeypatch, case):  # noqa: F811
    from types import SimpleNamespace

    from apps.accounts import account_purge, security_alerts
    from apps.accounts.account_restore import restorable

    user = person("rules-purge")
    with django_capture_on_commit_callbacks(execute=True):
        security_alerts.create(user, "new_device")
    token = _token(mail, "security_login_new_device")
    before = timezone.now()
    due = before + (timedelta(hours=1) if case == "one hour" else timedelta(days=90))
    if case != "not pending":
        _delete(user, django_capture_on_commit_callbacks)
        User.objects.filter(pk=user.pk).update(deletion_purge_after=due)
    used = _not_me(token, django_capture_on_commit_callbacks)
    assert used.status_code == 200 and used.data["deletion_pending"] is (case != "not pending"), used.data
    user.refresh_from_db()
    if case == "not pending":
        assert user.deletion_purge_after is None
        return
    if case == "ninety days":
        assert user.deletion_purge_after == due
        return
    assert user.deletion_purge_after >= before + timedelta(hours=48)
    later = timezone.now() + timedelta(hours=2)
    monkeypatch.setattr(account_purge, "timezone", SimpleNamespace(now=lambda: later))
    counts = {"purged": 0, "skipped": 0, "failed": 0}
    account_purge.purge_account(user.pk, counts)
    user.refresh_from_db()
    assert counts == {"purged": 0, "skipped": 0, "failed": 0}
    assert user.purge_started_at is None and restorable(user, now=later) is True


def test_an_account_whose_address_moved_cannot_be_linked_until_the_link_expires(
        mail):  # noqa: F811
    from apps.accounts.account_merge_eligibility import source_refusal

    source, survivor = converted("rules-source"), person("rules-survivor")
    User.objects.filter(pk=source.pk).update(email_verified_at=timezone.now())
    assert source_refusal(source, survivor) is None
    from apps.accounts import audit_events, security_alerts
    security_alerts.email_changed(source, "left@example.test")
    assert source_refusal(source, survivor) == "merge_not_allowed"
    SecurityAlert.objects.filter(user=source).update(sent_at=timezone.now() - timedelta(days=30),
                                                     expires_at=timezone.now() - timedelta(days=1))
    assert source_refusal(source, survivor) is None
    audit_events.record_auth_event(source, "auth.email_changed", target=source, meta={"via": "control"})
    assert source_refusal(source, survivor) is None
    audit_events.record_auth_event(source, "auth.email_changed", target=source)
    assert source_refusal(source, survivor) == "merge_not_allowed"


def test_a_factor_added_since_an_open_alert_moves_no_staff_authority(mail):  # noqa: F811
    from apps.accounts import security_alerts
    from apps.accounts.account_merge_authority import withheld
    from apps.accounts.models import AccountMergeIntent

    source = person("rules-factor")
    security_alerts.create(source, "new_device")
    intent = AccountMergeIntent(method="credentials")
    assert withheld(intent, source) is False
    enrolled(source)
    assert withheld(intent, source) is True
    SecurityAlert.objects.filter(user=source).update(used_at=timezone.now())
    assert withheld(intent, source) is False


@pytest.mark.parametrize("newer, status", [(True, 400), (False, 200)])
def test_a_password_proof_needs_a_factor_older_than_every_open_alert(outbox, newer, status):  # noqa: F811
    from apps.accounts.models import UserMFA

    survivor, source = person("rules-proof"), converted("rules-proof-source")
    _row, secret = enrolled(source)
    now = timezone.now()
    SecurityAlert.objects.create(user=source, kind="mfa_changed", nonce_digest="n" * 64,
                                 sent_at=now, expires_at=now + timedelta(days=14))
    if not newer:
        UserMFA.objects.filter(user=source).update(enabled_at=now - timedelta(days=30))
    client = client_for(survivor)
    intent = start(client, source.username, "credentials").data["intent_id"]
    proved = client.post(url(intent, "prove"), {"password": MERGE_PASSWORD, "otp": totp(secret, int(now.timestamp() // 30))},
                         format="json")
    assert proved.status_code == status, proved.data
    if newer:
        assert proved.data["code"] == "proof_failed"


def test_the_link_of_a_linked_account_changes_nothing_and_says_so(mail, django_capture_on_commit_callbacks):  # noqa: F811
    user, other = person("rules-shell"), person("rules-other")
    _change(user, mail, django_capture_on_commit_callbacks)
    token = _token(mail, "security_email_changed")
    with transaction.atomic(), connection.cursor() as cursor:
        cursor.execute("SELECT set_config('app.account_unification_run_id', %s, true)", [str(uuid4())])
        shell(user, other, timezone.now())
    assert _undo_preview(token) == {"preview": True, "linked_elsewhere": True}
    for _ in range(2):
        answer = _not_me(token, django_capture_on_commit_callbacks)
        assert answer.status_code == 200 and answer.data["linked_elsewhere"] is True, answer.data
    assert AuditLog.objects.filter(action="auth.not_me_used", target_id=str(user.pk)).count() == 2


@pytest.mark.parametrize("staff", [True, False])
def test_open_staff_invitations_end_and_managers_are_told(
        mail, resets, django_capture_on_commit_callbacks, monkeypatch, staff):  # noqa: F811
    from apps.accounts import authority_summary_notices, security_alerts
    from tests.return_helpers import make_space

    told = []
    monkeypatch.setattr(authority_summary_notices, "enqueue", lambda receipt, space=None: told.append((receipt.action, space.pk)))
    space, user = make_space(f"rules-staff-{staff}".lower()), person("rules-staff")
    if staff:
        grant_staff_role(user, space, role_slug="inventory_manager")
    with django_capture_on_commit_callbacks(execute=True):
        security_alerts.create(user, "new_device")
    row = _invitation(space, user)
    used = _not_me(_token(mail, "security_login_new_device"), django_capture_on_commit_callbacks).data
    assert used["removed"]["staff_invitations"] == 1 and used["check_spaces"] is staff, used
    row.refresh_from_db()
    assert row.revoked_at and AuditLog.objects.filter(action="staff_invitation.revoked", makerspace=space).exists()
    assert told == ([("account.authority_notice_queued", space.pk)] if staff else [])


def _invitation(space, user):
    return StaffInvitation.objects.create(
        makerspace=space, role=space.roles.get(slug="inventory_manager"), email_ciphertext=encrypt_value("new@example.test"),
        token_digest="a" * 64, created_by=user, expires_at=timezone.now() + timedelta(days=2))
