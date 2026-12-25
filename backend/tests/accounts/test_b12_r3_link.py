"""Round 3 F1, F2 and F5: the one-time sign-in link can be sent again and keeps to the sign-in rules."""

from datetime import timedelta

import pytest
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts import security_alerts, security_sign_in_link
from apps.accounts.models import IPAccessRule, User
from apps.accounts.models_login_methods import PlatformLoginMethods
from apps.accounts.models_mfa import MFAChallenge
from apps.accounts.models_social import SocialIdentity
from apps.accounts.views_security_alerts import SecurityAlertNotMeView, SecurityAlertSignInView
from tests.accounts.login_risk_helpers import ORIGIN, mail, person  # noqa: F401
from tests.accounts.mfa_helpers import enrolled

NOT_ME = "/api/v1/auth/security-alerts/not-me"
SIGN_IN = "/api/v1/auth/security-alerts/sign-in"


def test_only_the_route_that_starts_a_session_is_behind_the_ip_rules():
    assert SecurityAlertSignInView.login_ip_guard is True
    assert not getattr(SecurityAlertNotMeView, "login_ip_guard", False)
    assert SecurityAlertSignInView.throttle_scope != SecurityAlertNotMeView.throttle_scope


def _post(path, body, django_capture_on_commit_callbacks):
    with django_capture_on_commit_callbacks(execute=True):
        return APIClient().post(path, body, format="json", HTTP_ORIGIN=ORIGIN)


def _links(mail):
    return [item["text_body"].split("#signin=", 1)[1].split()[0] for item in mail
            if "#signin=" in item["text_body"]]


def _secured(username, mail, capture):
    """A member with password sign-in off has used "This wasn't me"."""
    policy = PlatformLoginMethods.load()
    policy.password_enabled = False
    policy.save()
    user = person(username)
    SocialIdentity.objects.create(user=user, provider="google", provider_sub=username)
    with capture(execute=True):
        security_alerts.create(user, "new_device")
    token = mail[-1]["text_body"].split("#token=", 1)[1].split()[0]
    assert _post(NOT_ME, {"token": token}, capture).status_code == 200
    return User.objects.get(pk=user.pk), token


@pytest.mark.django_db(transaction=True)  # the answer says what the mail sent after the commit became
def test_a_lost_link_can_be_sent_again_until_one_is_used(mail, django_capture_on_commit_callbacks):
    capture = django_capture_on_commit_callbacks
    _, token = _secured("b12-again", mail, capture)

    opened = _post(NOT_ME, {"token": token, "preview": True}, capture)
    again = _post(NOT_ME, {"token": token, "resend_link": True}, capture)
    first, second = _links(mail)

    assert opened.data == {"preview": True, "resend_link": True}
    assert again.data == {"sign_in_link": "sent", "can_resend": True}
    assert _post(SIGN_IN, {"sign_in_token": first}, capture).status_code == 400
    assert _post(SIGN_IN, {"sign_in_token": second}, capture).data["access"]
    assert _post(NOT_ME, {"token": token, "resend_link": True}, capture).data["code"] == "security_alert_used"


@pytest.mark.django_db
def test_an_alert_sends_at_most_three_links(mail, django_capture_on_commit_callbacks):
    capture = django_capture_on_commit_callbacks
    _, token = _secured("b12-cap", mail, capture)

    answers = [_post(NOT_ME, {"token": token, "resend_link": True}, capture) for _ in range(3)]

    assert [answer.status_code for answer in answers] == [200, 200, 400]
    assert answers[1].data["can_resend"] is False and len(_links(mail)) == 3


@pytest.mark.django_db
def test_a_link_stops_after_a_day_or_a_credential_change(mail, django_capture_on_commit_callbacks):
    capture = django_capture_on_commit_callbacks
    user, token = _secured("b12-late", mail, capture)
    MFAChallenge.objects.filter(user=user, context__purpose="sign_in_link").update(
        expires_at=timezone.now() - timedelta(seconds=1))

    assert _post(SIGN_IN, {"sign_in_token": _links(mail)[-1]}, capture).status_code == 400
    assert _post(NOT_ME, {"token": token, "resend_link": True}, capture).status_code == 200
    user.set_password("risk-pass-456!")
    user.save(update_fields=["password"])
    assert _post(SIGN_IN, {"sign_in_token": _links(mail)[-1]}, capture).status_code == 400
    assert _post(NOT_ME, {"token": token, "resend_link": True}, capture).status_code == 400


@pytest.mark.django_db
def test_a_person_with_an_authenticator_gets_a_challenge_not_a_session(mail):
    user = person("b12-link-factor")
    enrolled(user)
    raw = security_sign_in_link.create(User.objects.get(pk=user.pk))

    answer = APIClient().post(SIGN_IN, {"sign_in_token": raw}, format="json", HTTP_ORIGIN=ORIGIN)

    assert answer.status_code == 200 and "access" not in answer.data and answer.data.get("challenge")


@pytest.mark.django_db
def test_a_denied_address_cannot_redeem_and_previews_leave_the_action_open(
        mail, django_capture_on_commit_callbacks):
    user = person("b12-denied")
    raw = security_sign_in_link.create(user)
    IPAccessRule.objects.create(cidr="127.0.0.1", action="deny", created_by=person("b12-owner", account_kind="platform"))

    refused = APIClient().post(SIGN_IN, {"sign_in_token": raw}, format="json", HTTP_ORIGIN=ORIGIN)

    assert refused.json()["code"] == "ip_blocked"  # the guard answers before any DRF response
    assert MFAChallenge.objects.get(user=user).consumed_at is None
    with django_capture_on_commit_callbacks(execute=True):
        security_alerts.create(user, "new_device")
    token = mail[-1]["text_body"].split("#token=", 1)[1].split()[0]
    for _ in range(10):
        _post(NOT_ME, {"token": token, "preview": True}, django_capture_on_commit_callbacks)
    assert _post(NOT_ME, {"token": token}, django_capture_on_commit_callbacks).status_code == 200
