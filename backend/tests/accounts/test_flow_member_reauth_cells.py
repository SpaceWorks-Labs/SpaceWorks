"""FLOW-MEMBER (decision 1139): the reauthentication routes in each proof state, and the refusals that stamp nothing.

A proof is the caller's own session row, so there is no foreign id: the cells are the proof state (none, fresh,
expired), the anonymous caller, and a bad body that must never leave a stamp behind.
"""
from datetime import timedelta

import pytest
from cryptography.fernet import Fernet
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts import reauthentication as service
from apps.accounts.models_reauthentication import ReauthenticationSession
from tests.accounts.test_reauthentication import PASSWORD, ORIGIN, request, user  # noqa: F401

pytestmark = pytest.mark.django_db
ROUTES = ["auth-reauth", "auth-reauth-social-start", "auth-reauth-social-complete", "auth-reauth-social-factor",
          "auth-reauth-phone-start", "auth-reauth-phone-confirm", "auth-reauth-enrollment-email",
          "auth-reauth-enrollment-confirm", "auth-reauth-passkey", "auth-reauth-passkey-options"]


@pytest.fixture(autouse=True)
def config(settings):
    settings.API_CLIENT_ENC_KEY = Fernet.generate_key().decode()
    settings.CORS_ALLOWED_ORIGINS = [ORIGIN]
    settings.PLATFORM_STAFF_ORIGINS = [ORIGIN]


def _client(user):  # noqa: F811
    req = request(user)
    client = APIClient()
    client.force_authenticate(user, token=req.auth)
    return client, req


@pytest.mark.parametrize("name", ROUTES)
def test_anonymous_is_401_and_stamps_no_proof(name):
    assert APIClient().post(reverse(name), {}, format="json").status_code == 401
    assert not ReauthenticationSession.objects.exists()


def test_password_step_up_in_each_proof_state(user):  # noqa: F811
    client, req = _client(user)
    url = reverse("auth-reauth")
    # none: a wrong password is refused and stamps nothing
    assert client.post(url, {"password": "wrong"}, format="json").status_code in (400, 401, 403)
    assert not ReauthenticationSession.objects.filter(auth_time__isnull=False).exists()
    # none -> fresh
    assert client.post(url, {"password": PASSWORD}, format="json").status_code == 200
    first = service.current(req).auth_time
    assert first is not None and service.require_recent_reauth(req)
    # fresh: proving again is allowed and never moves the stamp backwards
    assert client.post(url, {"password": PASSWORD}, format="json").status_code == 200
    assert service.current(req).auth_time >= first
    # expired: the window passes, the gate refuses, a new proof renews it
    ReauthenticationSession.objects.update(auth_time=timezone.now() - service.WINDOW - timedelta(minutes=1))
    with pytest.raises(Exception) as refused:
        service.require_recent_reauth(req)
    assert getattr(refused.value, "default_code", "") == "permission_denied" or "recent_reauth_required" in str(refused.value)
    assert client.post(url, {"password": PASSWORD}, format="json").status_code == 200
    assert service.require_recent_reauth(req)


@pytest.mark.parametrize("name", [n for n in ROUTES if n != "auth-reauth"])
def test_a_bad_body_is_refused_with_4xx_and_stamps_no_proof(name, user):  # noqa: F811
    client, _req = _client(user)
    response = client.post(reverse(name), {"code": "000000", "challenge": "nope", "token": "nope"}, format="json")
    assert 400 <= response.status_code < 500, (name, response.status_code)
    assert not ReauthenticationSession.objects.filter(auth_time__isnull=False).exists()
