"""B11 F2-F4 against the database: the MFA-reset rule, the wrong-code hold, session revocation."""

from datetime import timedelta

import pytest
from cryptography.fernet import Fernet
from django.contrib.sessions.backends.db import SessionStore
from django.contrib.sessions.models import Session
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts import mfa_hold, mfa_reset
from apps.accounts.credential_revocation_helpers import revoke_authentication
from apps.accounts.mfa_crypto import recovery_codes, totp
from apps.accounts.models import SecurityAlert, User
from apps.accounts.models_mfa import UserMFA
from apps.makerspaces.models import Makerspace, MakerspaceMembership
from tests.accounts.account_factories import make_staff
from tests.accounts.mfa_helpers import enrolled
from tests.accounts.test_mfa_reset_rule import manager_client, reset_url, with_factors

pytestmark = pytest.mark.django_db
PASSWORD = "Strong account password 41!"
ORIGIN = "http://localhost:5000"


@pytest.fixture(autouse=True)
def keys(settings):
    settings.API_CLIENT_ENC_KEY = Fernet.generate_key().decode()
    settings.PLATFORM_STAFF_ORIGINS = [ORIGIN]
    settings.CORS_ALLOWED_ORIGINS = [ORIGIN]


def test_space_manager_cannot_reset_former_staff():
    space = Makerspace.objects.create(name="Former", slug="former-b11")
    manager = make_staff(space, username="b11-manager", password=PASSWORD)
    person = with_factors(make_staff(space, username="b11-former", password=PASSWORD, role_slug="inventory_manager"))
    row = MakerspaceMembership.staff_tracks.get(user=person, makerspace=space)
    MakerspaceMembership.staff_tracks.filter(pk=row.pk).update(status="revoked")
    before = UserMFA.objects.get(user=person).version
    assert mfa_reset.rule_for(manager, person, space) is None
    response = manager_client(manager).post(reset_url(space, row), {"reason": "Lost phone"}, format="json")
    assert response.status_code == 403 and response.data["code"] == "mfa_reset_not_allowed"
    assert UserMFA.objects.get(user=person).version == before


def _attempt(client, user, code):
    client.cookies.clear()
    first = client.post("/api/v1/auth/login", {"username": user.username, "password": PASSWORD,
                                              "context": user.account_kind}, format="json")
    assert first.status_code == 200, first.data
    return client.post("/api/v1/auth/mfa/verify", {"challenge": first.data["challenge"], "code": code},
                       format="json")


def test_wrong_codes_across_challenges_hold_totp_but_not_recovery(monkeypatch):
    monkeypatch.setattr(mfa_hold, "FAILURE_LIMIT", 3)
    user = User.objects.create_user(username="b11-held", email="held@example.test", password=PASSWORD)
    codes, digests = recovery_codes()
    _, secret = enrolled(user, recovery_digests=digests)
    client = APIClient()
    for _ in range(3):
        assert _attempt(client, user, "invalid").status_code == 401
    row = UserMFA.objects.get(user=user)
    assert row.failed_attempts == 3 and mfa_hold.held(row)
    assert SecurityAlert.objects.filter(user=user, kind="lockout").count() == 1
    assert _attempt(client, user, totp(secret, int(timezone.now().timestamp() // 30))).status_code == 401
    assert _attempt(client, user, codes[0]).status_code == 200
    row.refresh_from_db()
    assert row.failed_attempts == 0 and row.held_until is None


def _session(user, *, expired):
    store = SessionStore()
    store["_auth_user_id"] = str(user.pk)
    store.create()
    if expired:
        Session.objects.filter(pk=store.session_key).update(expire_date=timezone.now() - timedelta(days=1))


def test_revocation_never_decodes_expired_sessions(monkeypatch):
    user = User.objects.create_user(username="b11-out", password=PASSWORD)
    other = User.objects.create_user(username="b11-other", password=PASSWORD)
    for _ in range(3):
        _session(other, expired=True)
    _session(user, expired=False)
    decoded, original = [], Session.get_decoded
    monkeypatch.setattr(Session, "get_decoded", lambda self: decoded.append(self.pk) or original(self))
    assert revoke_authentication(user, now=timezone.now())["django_sessions"] == 1
    assert len(decoded) == 1
