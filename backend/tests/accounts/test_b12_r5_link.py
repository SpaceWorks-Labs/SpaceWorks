"""Round 5 (decision 2320): the sign-in link after a reset, its retries and mails that never left."""

from types import SimpleNamespace

import pytest
from django.template.loader import render_to_string
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts import mfa_reset, security_sign_in_link
from apps.accounts.models import User
from apps.accounts.models_login_methods import PlatformLoginMethods
from apps.accounts.models_mfa import MFAChallenge
from tests.accounts.login_risk_helpers import ORIGIN, mail, person  # noqa: F401
from tests.accounts.mfa_helpers import enrolled

SIGN_IN = "/api/v1/auth/security-alerts/sign-in"


@pytest.mark.parametrize("suffix", ["txt", "html"])
def test_the_reset_mail_carries_the_link_when_there_is_one(suffix):
    context = {"user": SimpleNamespace(display_name="A", username="a"), "link": "https://x.test/l",
               "expires_days": 14, "alert": SimpleNamespace(sent_at=timezone.now()),
               "sign_in_link": "https://x.test/security/not-me#signin=abc"}

    assert "#signin=abc" in render_to_string(f"email/security_mfa_changed.{suffix}", context)


def test_a_platform_account_is_never_held_a_link(monkeypatch):
    made = []
    monkeypatch.setattr("apps.accounts.staff_identity.is_platform", lambda user: True)
    monkeypatch.setattr(security_sign_in_link, "needed", lambda user, found: True)
    monkeypatch.setattr(security_sign_in_link, "create", lambda user: made.append(user))
    security_sign_in_link.hold_for_reset(object())

    assert made == []


@pytest.mark.django_db
def test_a_reset_mails_one_link_that_signs_the_person_in(mail, django_capture_on_commit_callbacks):
    policy = PlatformLoginMethods.load()
    policy.password_enabled = False
    policy.save()
    user = person("b12-r5-reset")
    enrolled(user)
    admin = person("b12-r5-admin", is_superuser=True)

    with django_capture_on_commit_callbacks(execute=True):
        mfa_reset.reset(admin, User.objects.get(pk=user.pk), "lost phone")

    links = [item["text_body"].split("#signin=", 1)[1].split()[0] for item in mail
             if "#signin=" in item["text_body"]]
    assert len(links) == 1
    answer = APIClient().post(SIGN_IN, {"sign_in_token": links[0]}, format="json", HTTP_ORIGIN=ORIGIN)
    assert answer.status_code == 200 and answer.data["access"]
