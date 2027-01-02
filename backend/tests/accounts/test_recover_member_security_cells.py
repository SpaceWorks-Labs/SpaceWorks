"""RECOVER-MEMBER (decision 1217): switched-off, unverified and role cells of the passkey and phone routes.

Each route is addressed by its literal path so the citation check can see it. The decided contracts pinned here:

* A platform switch only stops NEW ceremonies and sign-ins; it never deletes a credential. A person can still rename or
  remove a passkey while passkeys are off, and a phone number can always be unlinked.
* A phone sign-in code that was issued before the switch went off is refused at confirm (404) but is not consumed.
* A phone LINK code only attaches a number to the caller's own account and mints no session, so it is not gated on SMS.
"""
from datetime import timedelta

import pytest
from django.core.cache import cache
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.models import PlatformLoginMethods, User
from apps.accounts.models_phone import PhoneChallengePurpose, PhoneVerificationChallenge
from apps.accounts.models_webauthn import WebAuthnCredential
from apps.accounts.services_phone import _digest
from apps.audit.models import AuditLog
from apps.integrations.models_sms import PlatformSmsSettings
from tests.accounts.passkey_helpers import SoftAuthenticator
from tests.accounts.test_passkey_rp_id import ORIGIN, PASSWORD, origins, register, session  # noqa: F401
from tests.accounts.test_phone_auth_p8 import NUMBER, code_from, sms_on, verified_member  # noqa: F401
from tests.return_helpers import authenticated_client, make_user

pytestmark = pytest.mark.django_db

PK_REGISTER_OPTIONS = "/api/v1/auth/passkeys/register/options"
PK_REGISTER_VERIFY = "/api/v1/auth/passkeys/register/verify"
PK_AUTHENTICATE_OPTIONS = "/api/v1/auth/passkeys/authenticate/options"
PK_AUTHENTICATE_VERIFY = "/api/v1/auth/passkeys/authenticate/verify"
PHONE_LOGIN_CONFIRM = "/api/v1/auth/phone/login/confirm"
PHONE_LINK_START = "/api/v1/auth/phone/link/start"
PHONE_LINK_CONFIRM = "/api/v1/auth/phone/link/confirm"
PHONE = "/api/v1/auth/phone"
UNAVAILABLE = "Phone sign-in is not available on this deployment."
GENERIC_ERROR = "Invalid or expired verification code."


def _switch(**fields):
    PlatformLoginMethods.objects.update_or_create(pk=1, defaults=fields)
    cache.clear()


def _person(name):
    return User.objects.create_user(name, password=PASSWORD)


# --- passkeys switched off -------------------------------------------------------------------------------------


def test_register_options_and_verify_refuse_403_when_passkeys_are_off_and_store_nothing(origins):  # noqa: F811
    person = _person("rm-pk-off-register")
    api = session(person)
    options = api.post(PK_REGISTER_OPTIONS)
    assert options.status_code == 200, options.data
    body = {"ceremony": options.data["ceremony"], "name": "Off",
            "credential": SoftAuthenticator().register(options.data["options"])}
    _switch(passkeys_enabled=False)
    refused = api.post(PK_REGISTER_OPTIONS)
    assert refused.status_code == 403 and refused.data["code"] == "passkeys_unavailable"
    verify = api.post(PK_REGISTER_VERIFY, body, format="json")
    assert verify.status_code == 403 and verify.data["code"] == "passkeys_unavailable"
    assert not WebAuthnCredential.objects.filter(user=person).exists()
    assert not AuditLog.objects.filter(action="auth.passkey_registered").exists()
    _switch(passkeys_enabled=True)  # the refusal consumed nothing: the same ceremony still completes
    assert api.post(PK_REGISTER_VERIFY, body, format="json").status_code == 200
    assert WebAuthnCredential.objects.filter(user=person).count() == 1


def test_authenticate_verify_is_the_generic_400_and_signs_nobody_in_when_passkeys_are_off(origins):  # noqa: F811
    person = _person("rm-pk-off-authenticate")
    authenticator, _done = register(person)
    api = APIClient()
    options = api.post(PK_AUTHENTICATE_OPTIONS, HTTP_ORIGIN=ORIGIN)
    assert options.status_code == 200, options.data
    _switch(passkeys_enabled=False)
    refused = api.post(PK_AUTHENTICATE_VERIFY, {"ceremony": options.data["ceremony"],
                       "credential": authenticator.assertion(options.data["options"])},
                       format="json", HTTP_ORIGIN=ORIGIN)
    assert refused.status_code == 400 and refused.data["code"] == "passkey_failed"
    assert "access" not in refused.data
    assert AuditLog.objects.filter(action="auth.passkey_login_failed").count() == 1
    assert not AuditLog.objects.filter(action="auth.passkey_login_succeeded").exists()


def test_a_stored_passkey_can_still_be_renamed_and_removed_when_passkeys_are_off(origins):  # noqa: F811
    person = _person("rm-pk-off-detail")
    register(person)
    row = WebAuthnCredential.objects.get(user=person)
    _switch(passkeys_enabled=False)
    api = session(person)
    renamed = api.patch(f"/api/v1/auth/passkeys/{row.pk}", {"name": "Parked"}, format="json")
    assert renamed.status_code == 200 and renamed.data["name"] == "Parked"
    removed = api.delete(f"/api/v1/auth/passkeys/{row.pk}")
    assert removed.status_code == 200
    assert not WebAuthnCredential.objects.filter(pk=row.pk).exists()


def test_register_verify_is_401_anonymous_and_403_without_recent_reauthentication(origins):  # noqa: F811
    person = _person("rm-pk-verify-roles")
    options = session(person).post(PK_REGISTER_OPTIONS)
    assert options.status_code == 200, options.data
    body = {"ceremony": options.data["ceremony"], "credential": SoftAuthenticator().register(options.data["options"])}
    assert APIClient().post(PK_REGISTER_VERIFY, body, format="json").status_code == 401
    stale = session(person, recent=False).post(PK_REGISTER_VERIFY, body, format="json")
    assert stale.status_code == 403 and stale.data["code"] == "recent_reauth_required"
    assert not WebAuthnCredential.objects.filter(user=person).exists()


# --- phone ----------------------------------------------------------------------------------------------------


def test_phone_login_confirm_is_404_when_phone_sign_in_is_off_and_the_issued_code_is_not_spent(sms_on):  # noqa: F811
    user = verified_member("rm-phone-login-off")
    api = APIClient()
    assert api.post("/api/v1/auth/phone/login/start", {"phone": NUMBER}, format="json").status_code == 200
    code = code_from(sms_on)
    _switch(phone_enabled=False)
    refused = api.post(PHONE_LOGIN_CONFIRM, {"phone": NUMBER, "code": code}, format="json")
    assert refused.status_code == 404 and str(refused.json()["detail"]) == UNAVAILABLE
    challenge = PhoneVerificationChallenge.objects.get(user=user)
    assert challenge.consumed_at is None and challenge.failed_attempts == 0
    _switch(phone_enabled=True)
    done = api.post(PHONE_LOGIN_CONFIRM, {"phone": NUMBER, "code": code}, format="json")
    assert done.status_code == 200 and done.json()["access"]


def test_phone_login_confirm_refuses_an_unverified_number_with_the_generic_400(sms_on):  # noqa: F811
    user = make_user("rm-phone-login-unverified", password="pw-strong-123")
    User.objects.filter(pk=user.pk).update(phone_e164=NUMBER, phone_verified_at=None)
    now = timezone.now()
    PhoneVerificationChallenge.objects.create(
        user=user, purpose=PhoneChallengePurpose.LOGIN, phone_e164=NUMBER, code_digest=_digest("123456", NUMBER),
        expires_at=now + timedelta(minutes=5), last_sent_at=now)
    refused = APIClient().post(PHONE_LOGIN_CONFIRM, {"phone": NUMBER, "code": "123456"}, format="json")
    assert refused.status_code == 400 and refused.json() == {"detail": GENERIC_ERROR, "code": "invalid"}
    assert AuditLog.objects.filter(action="auth.phone_login_failed").count() == 1
    user.refresh_from_db()
    assert user.phone_verified_at is None


def test_phone_link_start_is_404_when_sms_is_not_configured_and_sends_nothing(sms_on):  # noqa: F811
    PlatformSmsSettings.objects.filter(pk=1).update(is_enabled=False)
    user = make_user("rm-phone-link-off", password="pw-strong-123")
    refused = authenticated_client(user).post(PHONE_LINK_START, {"phone": NUMBER}, format="json")
    assert refused.status_code == 404 and str(refused.json()["detail"]) == UNAVAILABLE
    assert sms_on == [] and not PhoneVerificationChallenge.objects.filter(user=user).exists()


def test_phone_link_confirm_still_attaches_a_code_issued_before_sms_was_switched_off(sms_on):  # noqa: F811
    user = make_user("rm-phone-confirm-off", password="pw-strong-123")
    api = authenticated_client(user)
    assert api.post(PHONE_LINK_START, {"phone": NUMBER}, format="json").status_code == 200
    code = code_from(sms_on)
    PlatformSmsSettings.objects.filter(pk=1).update(is_enabled=False)
    done = api.post(PHONE_LINK_CONFIRM, {"phone": NUMBER, "code": code}, format="json")
    assert done.status_code == 200 and done.json() == {"phone_e164": NUMBER, "verified": True}
    user.refresh_from_db()
    assert user.phone_verified_at is not None


def test_an_unverified_number_is_relinked_by_link_start_and_confirm_and_a_wrong_code_changes_nothing(sms_on):  # noqa: F811
    user = make_user("rm-phone-relink", password="pw-strong-123")
    User.objects.filter(pk=user.pk).update(phone_e164=NUMBER, phone_verified_at=None)
    user.refresh_from_db()  # the sign-in proof belongs to the account as it is now, with this number
    api = authenticated_client(user)
    started = api.post(PHONE_LINK_START, {"phone": NUMBER}, format="json")
    assert started.status_code == 200 and started.json() == {"detail": "Verification code sent."}
    assert [message["to"] for message in sms_on] == [NUMBER]
    wrong = api.post(PHONE_LINK_CONFIRM, {"phone": NUMBER, "code": "000000"}, format="json")
    assert wrong.status_code == 400 and wrong.json() == {"detail": GENERIC_ERROR, "code": "invalid"}
    user.refresh_from_db()
    assert user.phone_verified_at is None
    done = api.post(PHONE_LINK_CONFIRM, {"phone": NUMBER, "code": code_from(sms_on)}, format="json")
    assert done.status_code == 200 and done.json() == {"phone_e164": NUMBER, "verified": True}
    user.refresh_from_db()
    assert user.phone_verified_at is not None


def test_phone_unlink_works_when_sms_is_switched_off(sms_on):  # noqa: F811
    user = verified_member("rm-phone-unlink-off")
    PlatformSmsSettings.objects.filter(pk=1).update(is_enabled=False)
    done = authenticated_client(user).delete(PHONE)
    assert done.status_code == 200 and done.json() == {"phone_e164": "", "verified": False}
    user.refresh_from_db()
    assert user.phone_e164 == "" and user.phone_verified_at is None


def test_phone_link_start_and_confirm_are_401_for_anonymous(sms_on):  # noqa: F811
    assert APIClient().post(PHONE_LINK_START, {"phone": NUMBER}, format="json").status_code == 401
    assert APIClient().post(PHONE_LINK_CONFIRM, {"phone": NUMBER, "code": "123456"}, format="json").status_code == 401
    assert not PhoneVerificationChallenge.objects.exists()
