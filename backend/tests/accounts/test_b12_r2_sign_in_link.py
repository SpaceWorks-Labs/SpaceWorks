"""Round 2 F4 (decision 2244): the last way in is never removed without giving another one."""

from types import SimpleNamespace

import pytest
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts import security_alerts, security_sign_in_link
from apps.accounts.models import User
from apps.accounts.models_login_methods import PlatformLoginMethods
from apps.accounts.models_social import SocialIdentity
from apps.accounts.mfa_crypto import totp
from tests.accounts.login_risk_helpers import ORIGIN, mail, person  # noqa: F401
from tests.accounts.mfa_helpers import enrolled

NOT_ME = "/api/v1/auth/security-alerts/not-me"


@pytest.mark.parametrize("password,passkeys,older,expected", [
    (True, False, False, False), (False, False, False, True), (False, True, False, True),
    (False, True, True, False), (False, False, True, True),
])
def test_a_link_is_needed_only_when_nothing_else_is_left(monkeypatch, password, passkeys, older, expected):
    policy = SimpleNamespace(password_enabled=password, passkeys_enabled=passkeys)
    monkeypatch.setattr(PlatformLoginMethods, "load", classmethod(lambda cls: policy))
    monkeypatch.setattr("apps.accounts.staff_identity.is_person", lambda user: True)
    monkeypatch.setattr("apps.accounts.staff_identity.has_staff_role", lambda user, *_rest: False)

    assert security_sign_in_link.needed(object(), {"kept_passkeys": older}) is expected


@pytest.mark.django_db(transaction=True)  # the answer says what the mail sent after the commit became
def test_password_off_emails_a_link_that_signs_in_once(mail, django_capture_on_commit_callbacks):
    policy = PlatformLoginMethods.load()
    policy.password_enabled = False
    policy.save()
    user = person("b12-link")
    User.objects.filter(pk=user.pk).update(email_verified_at=timezone.now())
    SocialIdentity.objects.create(user=user, provider="google", provider_sub="private-relay")
    with django_capture_on_commit_callbacks(execute=True):
        security_alerts.create(user, "new_device")
    token = mail[-1]["text_body"].split("#token=", 1)[1].split()[0]
    client = APIClient()

    with django_capture_on_commit_callbacks(execute=True):
        used = client.post(NOT_ME, {"token": token}, format="json", HTTP_ORIGIN=ORIGIN).data

    assert used["sign_in_link"] == "sent" and used["password_reset_requested"] is False
    link = mail[-1]["text_body"].split("#signin=", 1)[1].split()[0]
    sign_in = NOT_ME.replace("not-me", "sign-in")
    first = client.post(sign_in, {"sign_in_token": link}, format="json", HTTP_ORIGIN=ORIGIN)
    assert first.status_code == 200 and first.data["access"] and first.data["surface"] == "member"
    again = client.post(sign_in, {"sign_in_token": link}, format="json", HTTP_ORIGIN=ORIGIN)
    assert again.status_code == 400 and again.data["code"] == "security_alert_used"


@pytest.mark.django_db
def test_the_link_is_not_a_second_factor_challenge():
    user = person("b12-link-mfa")
    secret = enrolled(user)[1]
    raw = security_sign_in_link.create(user)

    refused = APIClient().post("/api/v1/auth/mfa/verify", {"challenge": raw, "code": totp(secret, int(timezone.now().timestamp() // 30))},
                               format="json", HTTP_ORIGIN=ORIGIN)

    assert refused.status_code in (400, 401, 403)
