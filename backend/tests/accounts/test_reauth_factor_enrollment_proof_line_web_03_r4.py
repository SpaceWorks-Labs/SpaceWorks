"""line-web-03-r4 F1: a provider sign-in completed by an emailed or SMS code counts as the fresh
provider proof authenticator enrollment needs, exactly as a fresh provider sign-in does on its own.

The first test is database-free; the others need PostgreSQL.
"""

from contextlib import nullcontext
from types import SimpleNamespace

import pytest
from cryptography.fernet import Fernet
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied

from apps.accounts import reauthentication as service, reauthentication_factors as factors
from apps.accounts import reauthentication_intents as intents


class Row(SimpleNamespace):
    def save(self, update_fields=None):
        self.saved = update_fields


def test_confirmed_factor_stamps_the_provider_proof_then_the_step_up(monkeypatch):
    user = SimpleNamespace(pk=3, email="m@example.test", email_verified_at=timezone.now())
    token, code = "tok", "123456"
    row = Row(attempts=0, consumed_at=None, context={
        "provider": "github", "subject": "linked", "method": "email_code", "email": user.email,
        "code_digest": factors._email_digest(code, token)})
    stamps = []
    monkeypatch.setattr(factors.transaction, "atomic", lambda: nullcontext())
    monkeypatch.setattr(intents, "_checked", lambda request, raw, purpose: row)
    monkeypatch.setattr(factors.SocialIdentity, "objects", SimpleNamespace(
        filter=lambda **kw: SimpleNamespace(exists=lambda: True)))
    monkeypatch.setattr(service, "stamp", lambda request, field="auth_time": stamps.append(field))
    assert factors.confirm_factor(SimpleNamespace(user=user), token=token, code=code)["verified"]
    assert stamps == ["social_verified_at", "auth_time"] and row.consumed_at


@pytest.fixture
def configured(settings):
    from tests.accounts.test_reauthentication import ORIGIN
    settings.API_CLIENT_ENC_KEY = Fernet.generate_key().decode()
    settings.CORS_ALLOWED_ORIGINS = [ORIGIN]
    settings.PLATFORM_STAFF_ORIGINS = [ORIGIN]


def _stale_provider_factor(user, monkeypatch):
    from apps.accounts.models_social import SocialIdentity
    from tests.accounts.test_reauthentication import request
    SocialIdentity.objects.create(user=user, provider="github", provider_sub="linked")
    req = request(user, surface="member")
    state, _ = intents._new(req, "social_reauth", provider="github", nonce="nonce")
    monkeypatch.setattr("apps.accounts.reauthentication_providers.provider_claims", lambda *a, **kw: {"sub": "linked"})
    delivered = {}
    monkeypatch.setattr("apps.integrations.dispatch.dispatch_email",
                        lambda **kw: delivered.update(kw) or SimpleNamespace(status="sent"))
    return req, intents.complete_social(req, state=state, nonce="nonce"), delivered


@pytest.mark.django_db
def test_passwordless_member_can_enroll_after_the_emailed_factor(configured, monkeypatch):
    from apps.accounts.models import User
    user = User.objects.create_user(username="r4-passwordless", email="r4@example.test",
                                    email_verified_at=timezone.now())
    user.set_unusable_password()
    user.save(update_fields=["password"])
    req, factor, delivered = _stale_provider_factor(user, monkeypatch)
    assert not factor["verified"] and factor["factor_required"] == "email_code"
    with pytest.raises(PermissionDenied):
        service.require_enrollment_proof(req)
    code = delivered["text_body"].split(" is ")[1].split(".")[0]
    assert factors.confirm_factor(req, token=factor["factor_token"], code=code)["verified"]
    service.require_enrollment_proof(req)
    assert service.require_recent_reauth(req).auth_time


@pytest.mark.django_db
def test_authenticator_account_keeps_no_pending_provider_proof(configured, monkeypatch):
    from apps.accounts.models import User
    from apps.accounts.mfa_crypto import totp
    from tests.accounts.mfa_helpers import enrolled
    user = User.objects.create_user(username="r4-mfa", email="r4-mfa@example.test",
                                    email_verified_at=timezone.now())
    user.set_unusable_password()
    user.save(update_fields=["password"])
    _, secret = enrolled(user)
    req, factor, _ = _stale_provider_factor(user, monkeypatch)
    assert factor["factor_required"] == "totp"
    code = totp(secret, int(timezone.now().timestamp() // 30))
    assert factors.confirm_factor(req, token=factor["factor_token"], code=code)["verified"]
    assert service.current(req).social_verified_at is None
