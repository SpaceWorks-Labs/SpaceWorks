"""Staff MFA grace and reset state commit alongside their audit records."""

import pytest
from django.utils import timezone

from apps.accounts import account_merge_shell, mfa_grace, mfa_reset
from apps.accounts.models import User
from apps.accounts.models_mfa import UserMFA
from apps.accounts.models_mfa_grace import StaffMfaGrace
from apps.audit import services as audit
from apps.audit.models import AuditLog

pytestmark = pytest.mark.django_db


def test_failed_grace_audit_rolls_back_the_new_grace(monkeypatch):
    user = User.objects.create_user(username="grace-audit")
    monkeypatch.setattr(mfa_grace, "_due", lambda _: True)

    def fail(*args, **kwargs):
        raise RuntimeError("audit unavailable")

    monkeypatch.setattr(audit, "record", fail)

    with pytest.raises(RuntimeError, match="audit unavailable"):
        mfa_grace.open_grace(user)

    assert not StaffMfaGrace.objects.filter(user=user).exists()


def test_merge_grace_is_audited_once():
    user = User.objects.create_user(username="merge-grace-audit")
    now = timezone.now()
    preview = {"grace_opens": True}

    assert account_merge_shell.open_grace(user, preview, now) is True
    assert account_merge_shell.open_grace(user, preview, now) is False
    assert AuditLog.objects.get(actor=user, action="auth.staff_mfa_grace_started").meta == {"source": "merge"}


def test_failed_reset_audit_rolls_back_factor_and_credential_changes(monkeypatch):
    user = User.objects.create_user(username="reset-audit")
    mfa = UserMFA.objects.create(user=user, enabled_at=timezone.now())
    generation = user.credential_generation
    record = audit.record

    def fail_reset(actor, action, **kwargs):
        if action == "auth.mfa_reset":
            raise RuntimeError("audit unavailable")
        return record(actor, action, **kwargs)

    monkeypatch.setattr(audit, "record", fail_reset)

    with pytest.raises(RuntimeError, match="audit unavailable"):
        mfa_reset.reset(None, user, "Host recovery", rule=mfa_reset.RULE_HOST)

    user.refresh_from_db()
    mfa.refresh_from_db()
    assert user.credential_generation == generation
    assert mfa.enabled_at is not None
    assert not AuditLog.objects.filter(action="account.credentials_revoked", target_id=str(user.pk)).exists()
