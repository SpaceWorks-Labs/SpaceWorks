"""line-web-03-r2 F8 (decision 2097): re-authentication accepts one unused recovery (backup) code.

The code is verified by the sign-in verifier, spent once and audited as ``auth.mfa_recovery_used``;
a six-digit authenticator code keeps working. PostgreSQL tests.
"""

import pytest
from cryptography.fernet import Fernet
from django.contrib.auth.hashers import make_password
from django.utils import timezone
from rest_framework.exceptions import AuthenticationFailed

from apps.accounts import reauthentication as service
from apps.accounts.mfa_crypto import totp
from apps.accounts.models import User
from apps.audit.models import AuditLog
from tests.accounts.mfa_helpers import enrolled
from tests.accounts.test_reauthentication import ORIGIN, PASSWORD, request

pytestmark = pytest.mark.django_db
BACKUP = "0123456789abcdef0123"


@pytest.fixture(autouse=True)
def config(settings):
    settings.API_CLIENT_ENC_KEY = Fernet.generate_key().decode()
    settings.CORS_ALLOWED_ORIGINS = [ORIGIN]
    settings.PLATFORM_STAFF_ORIGINS = [ORIGIN]


@pytest.fixture
def user():
    return User.objects.create_user(username="reauth-backup", password=PASSWORD,
                                   email="reauth-backup@example.test", email_verified_at=timezone.now())


def test_backup_code_reauthenticates_once_then_is_spent(user):
    row, _ = enrolled(user, recovery_digests=[make_password(BACKUP), make_password("ffffffffffffffffffff")])
    req = request(user)
    assert service.verify(req, password=PASSWORD, code=BACKUP)["verified"]
    assert service.require_recent_reauth(req).auth_time
    row.refresh_from_db()
    assert len(row.recovery_digests) == 1
    assert AuditLog.objects.filter(action="auth.mfa_recovery_used", actor=user).count() == 1
    assert AuditLog.objects.filter(action="auth.reauthenticated", actor=user).count() == 1
    with pytest.raises(AuthenticationFailed):
        service.verify(request(user), password=PASSWORD, code=BACKUP)
    row.refresh_from_db()
    assert len(row.recovery_digests) == 1


def test_backup_code_still_needs_the_password(user):
    row, _ = enrolled(user, recovery_digests=[make_password(BACKUP)])
    with pytest.raises(AuthenticationFailed):
        service.verify(request(user), password="wrong", code=BACKUP)
    row.refresh_from_db()
    assert len(row.recovery_digests) == 1


def test_six_digit_totp_still_reauthenticates(user):
    row, secret = enrolled(user, recovery_digests=[make_password(BACKUP)])
    step = int(timezone.now().timestamp() // 30)
    assert service.verify(request(user), password=PASSWORD, code=totp(secret, step))["verified"]
    row.refresh_from_db()
    assert row.last_step == step and len(row.recovery_digests) == 1



def test_provider_flow_authenticator_factor_takes_a_recovery_code_once(user, monkeypatch):
    from apps.accounts import reauthentication_factors as factors, reauthentication_intents as intents
    from apps.accounts.models_social import SocialIdentity
    user.set_unusable_password(); user.save(update_fields=["password"])
    row, _ = enrolled(user, recovery_digests=[make_password(BACKUP)])
    SocialIdentity.objects.create(user=user, provider="github", provider_sub="linked")
    req = request(user, surface="member")
    state, _ = intents._new(req, "social_reauth", provider="github", nonce="nonce")
    monkeypatch.setattr("apps.accounts.reauthentication_providers.provider_claims", lambda *a, **kw: {"sub": "linked"})
    factor = intents.complete_social(req, state=state, nonce="nonce")
    assert factor["factor_required"] == "totp"
    assert factors.confirm_factor(req, token=factor["factor_token"], code=BACKUP)["verified"]
    row.refresh_from_db()
    assert row.recovery_digests == []
    assert AuditLog.objects.filter(action="auth.mfa_recovery_used", actor=user).count() == 1
