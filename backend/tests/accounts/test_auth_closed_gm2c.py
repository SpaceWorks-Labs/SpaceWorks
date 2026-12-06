"""GAP-MEMBER2C (decisions 1169, 1174): the self routes in their closed state, with real credentials.

* PATCH auth/me with a real access token changes the language once; after the account is suspended the SAME token is
  refused exactly 401 `account_suspended` and nothing changes, no audit row;
* email-verification resend for an already verified address is the generic acknowledgement and issues no challenge;
* the passkey second-factor options for a challenge that was never issued are exactly 400 `passkey_failed`.
"""
import pytest
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.audit.models import AuditLog
from django.utils import timezone
from tests.accounts.test_member_registration_m1 import ACK, PASSWORD, RESEND_URL, authenticated

pytestmark = pytest.mark.django_db
ME = "/api/v1/auth/me"
LOGIN = "/api/v1/auth/login"


def _signed_in(username):
    user = User.objects.create_user(username, email=f"{username}@example.test", password=PASSWORD)
    client = APIClient()
    login = client.post(LOGIN, {"username": username, "password": PASSWORD}, format="json")
    assert login.status_code == 200, login.data
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {login.data['access']}")
    return user, client


def test_the_language_patch_works_once_and_the_same_token_is_401_account_suspended_after_suspension():
    user, client = _signed_in("gm2c-me")
    first = client.patch(ME, {"preferred_locale": "en"}, format="json")
    assert first.status_code == 200
    assert User.objects.get(pk=user.pk).preferred_locale == "en"
    User.objects.filter(pk=user.pk).update(access_status=User.AccessStatus.SUSPENDED)
    refused = client.patch(ME, {"preferred_locale": None}, format="json")
    assert (refused.status_code, refused.data["code"]) == (401, "account_suspended")
    assert User.objects.get(pk=user.pk).preferred_locale == "en"
    assert AuditLog.objects.filter(action="account.locale_changed").count() == 1


def test_resending_to_a_verified_address_is_the_generic_acknowledgement_and_issues_nothing():
    user = User.objects.create_user("gm2c-verified", email="verified@example.test", password=PASSWORD,
                                    email_verified_at=timezone.now())
    response = authenticated(user).post(RESEND_URL, format="json")
    assert (response.status_code, response.data) == (200, {"detail": ACK})
    assert user.email_challenges.count() == 0


def test_the_passkey_second_factor_options_for_a_challenge_never_issued_are_400_passkey_failed():
    response = APIClient().post("/api/v1/auth/mfa/passkey/options", {"challenge": "never-issued"}, format="json",
                                HTTP_ORIGIN="http://localhost:5000")
    assert (response.status_code, response.data["code"]) == (400, "passkey_failed")


@pytest.mark.parametrize("provider", ["google", "apple"])
def test_a_provider_the_deployment_does_not_offer_is_the_typed_404_social_unavailable(provider):
    people = User.objects.count()
    body = {"id_token": "t", "nonce": "n" * 32, "surface": "member", "delivery": "web", "client_platform": "web"}
    response = APIClient(raise_request_exception=False).post(f"/api/v1/auth/social/{provider}", body, format="json")
    assert (response.status_code, response.data["code"]) == (404, "social_unavailable")
    assert User.objects.count() == people
