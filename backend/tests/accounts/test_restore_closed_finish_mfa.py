"""MEMBER-FINISH-A (decisions 1208, 1220): the three restore entry points in their closed state, over HTTP.

* email: a restore link used at the purge deadline is exactly 400 and the account stays archived;
* phone: an OTP confirmed after the deadline passed is exactly 400, the challenge is spent and the account stays archived;
* social start: a web start from an origin that is not a registered member site, and a device start for a challenge
  that was never issued, are exactly 403 and create no restore intent.
The live control is the same link or number before the deadline (200 `restored`).
"""
import pytest
from tests.accounts.test_account_restore_delivery_m1d import phone_data, phone_user, start_login  # noqa: E402  (first: it fixes the import order)
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.accounts.models_account_restore import AccountRestoreIntent
from apps.accounts.models_phone import PhoneVerificationChallenge
from tests.accounts.restore_helpers_m1d import PASSWORD, archive, email_proof, restore_config  # noqa: F401
from tests.accounts.test_phone_auth_p8 import NUMBER, code_from, sms_on  # noqa: F401
from tests.accounts.test_support_m1d import account

pytestmark = pytest.mark.django_db
EMAIL = "/api/v1/auth/account/restore/email"
PHONE = "/api/v1/auth/account/restore/phone"
SOCIAL = "/api/v1/auth/account/restore/social/start"


def test_the_email_restore_link_is_live_before_the_deadline_and_400_at_it_and_the_account_stays_archived():
    live, closed = archive(), archive(account())
    ok = APIClient().post(EMAIL, {"email": live.email, "token": email_proof(live), "new_password": PASSWORD}, format="json")
    assert (ok.status_code, ok.data["restored"]) == (200, True)
    token = email_proof(closed)
    User.objects.filter(pk=closed.pk).update(deletion_purge_after=timezone.now())
    refused = APIClient().post(EMAIL, {"email": closed.email, "token": token, "new_password": PASSWORD}, format="json")
    assert refused.status_code == 400
    closed.refresh_from_db()
    assert not closed.is_active and closed.deletion_requested_at is not None and not closed.check_password(PASSWORD)


def test_the_phone_restore_is_400_after_the_deadline_with_the_challenge_spent_and_the_account_archived(sms_on):
    user = phone_user()
    start_login(NUMBER)
    code = code_from(sms_on)
    User.objects.filter(pk=user.pk).update(deletion_purge_after=timezone.now())
    refused = APIClient().post(PHONE, phone_data(code), format="json")
    assert refused.status_code == 400
    user.refresh_from_db()
    assert not user.is_active and user.deletion_requested_at is not None
    assert PhoneVerificationChallenge.objects.get(user=user).consumed_at is not None


def test_social_restore_start_is_403_from_an_unregistered_origin_and_for_a_challenge_never_issued():
    user = account()
    user.email = ""
    user.save()
    archive(user)
    web = APIClient().post(SOCIAL, {"username": user.username, "provider": "google", "delivery": "web",
                                    "redirect_uri": "https://evil.example.test/member"},
                           format="json", HTTP_ORIGIN="https://evil.example.test")
    assert web.status_code == 403
    device = APIClient().post(SOCIAL, {"username": user.username, "provider": "google", "delivery": "device",
                                       "client_platform": "android", "challenge": "never-issued"}, format="json")
    assert device.status_code == 403
    assert not AccountRestoreIntent.objects.exists()
