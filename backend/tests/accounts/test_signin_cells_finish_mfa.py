"""MEMBER-FINISH-A (decisions 1208, 1220): provider linking and authenticator enrolment, who may and when closed.

* POST auth/social/providers: anonymous is exactly 401; a platform account is 403 `social_invalid` and nothing is linked;
  a provider the deployment does not offer is 404 `social_unavailable`; a nonce that was never issued is 401
  `social_invalid`. The live control is the same member linking Google with a real nonce (200).
* POST auth/mfa: anonymous is exactly 401; a member with the wrong password is 401 and no challenge is started.
"""
import pytest
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.accounts.models_mfa import MFAChallenge
from apps.accounts.models_social import SocialIdentity
from tests.accounts.test_member_registration_m1 import PASSWORD, authenticated
from tests.accounts.test_social_auth import ORIGIN, configure_google, mock_claims, nonce
from tests.return_helpers import authenticated_client, make_user

pytestmark = pytest.mark.django_db
PROVIDERS = "/api/v1/auth/social/providers"
MFA = "/api/v1/auth/mfa"
BODY = {"provider": "google", "id_token": "provider-token", "nonce": "n" * 32, "client_platform": "web"}


def test_linking_a_provider_is_401_anonymous_and_403_social_invalid_for_a_platform_account(monkeypatch):
    configure_google()
    assert APIClient().post(PROVIDERS, BODY, format="json", HTTP_ORIGIN=ORIGIN).status_code == 401
    root = User.objects.create_user(username="mfa-link-root", password=PASSWORD, account_kind="platform",
                                    role=User.Role.SUPERADMIN, is_superuser=True, is_staff=True)
    client = authenticated(root)
    refused = client.post(PROVIDERS, BODY, format="json", HTTP_ORIGIN=ORIGIN)
    assert (refused.status_code, refused.data["code"]) == (403, "social_invalid")
    member = make_user("mfa-link-member", access_status=User.AccessStatus.ACTIVE)
    mock_claims(monkeypatch, sub="mfa-link-sub", email="other@example.test")
    member_client = authenticated_client(member)
    raw = nonce(member_client).data["nonce"]
    live = member_client.post(PROVIDERS, {**BODY, "nonce": raw}, format="json", HTTP_ORIGIN=ORIGIN)
    assert live.status_code == 200
    assert list(SocialIdentity.objects.values_list("user_id", flat=True)) == [member.pk]


def test_linking_is_404_social_unavailable_for_a_provider_not_offered_and_401_for_a_nonce_never_issued():
    member = make_user("mfa-link-closed", access_status=User.AccessStatus.ACTIVE)
    client = authenticated_client(member)
    off = client.post(PROVIDERS, BODY, format="json", HTTP_ORIGIN=ORIGIN)
    assert (off.status_code, off.data["code"]) == (404, "social_unavailable")
    configure_google()
    stale = client.post(PROVIDERS, BODY, format="json", HTTP_ORIGIN=ORIGIN)
    assert (stale.status_code, stale.data["code"]) == (401, "social_invalid")
    assert not SocialIdentity.objects.exists()


def test_authenticator_enrolment_is_401_anonymous_and_401_with_the_wrong_password_and_starts_no_challenge(monkeypatch):
    monkeypatch.setattr("apps.accounts.mfa_policy.mfa_login_enabled", lambda: True)
    assert APIClient().post(MFA, {"password": PASSWORD}, format="json").status_code == 401
    user = User.objects.create_user("mfa-enrol-wrong", email="mfa-enrol-wrong@example.test", password=PASSWORD)
    refused = authenticated(user).post(MFA, {"password": "Not the password 123!"}, format="json")
    assert refused.status_code == 401
    assert not MFAChallenge.objects.filter(user=user).exists()
