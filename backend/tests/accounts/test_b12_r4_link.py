"""Round 4 F2 and F3 (decision 2244): a link is used only by a completed sign-in; a refused mail is free."""

from datetime import timedelta
from types import SimpleNamespace

import pytest
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts import security_alerts, security_sign_in_link
from apps.accounts.mfa_crypto import totp
from apps.accounts.models import User
from apps.accounts.models_login_methods import PlatformLoginMethods
from apps.accounts.models_mfa import MFAChallenge
from apps.accounts.models_social import SocialIdentity
from tests.accounts.login_risk_helpers import ORIGIN, mail, person  # noqa: F401
from tests.accounts.mfa_helpers import enrolled

NOT_ME = "/api/v1/auth/security-alerts/not-me"
SIGN_IN = "/api/v1/auth/security-alerts/sign-in"


def _link(used=False, **context):
    return SimpleNamespace(consumed_at=timezone.now() if used else None, context=context)


def _renewable(monkeypatch, *links, refused=()):
    monkeypatch.setattr(security_sign_in_link, "_links", lambda user, alert: list(links))
    monkeypatch.setattr(security_sign_in_link, "_unchanged", lambda link, user: True)
    monkeypatch.setattr(security_sign_in_link, "_undelivered", lambda found: set(refused), raising=False)
    return security_sign_in_link.renewable(object(), 1)


def test_an_unpassed_second_factor_leaves_the_link_unused(monkeypatch):
    assert _renewable(monkeypatch, _link(used=True, challenged=True)) is True
    assert _renewable(monkeypatch, _link(used=True, challenged=True, completed=True)) is False


def test_refused_mails_do_not_use_up_the_three_links(monkeypatch):
    links = [_link(), _link(used=True), _link(used=True)]

    assert _renewable(monkeypatch, *links, refused={1, 2, 3}) is True
    assert _renewable(monkeypatch, *links) is False


def _post(path, body, capture):
    with capture(execute=True):
        return APIClient().post(path, body, format="json", HTTP_ORIGIN=ORIGIN)


def _links(mail):
    return [item["text_body"].split("#signin=", 1)[1].split()[0] for item in mail
            if "#signin=" in item["text_body"]]


def _secured(username, mail, capture):
    policy = PlatformLoginMethods.load()
    policy.password_enabled = False
    policy.save()
    user = person(username)
    secret = enrolled(user)[1]
    SocialIdentity.objects.create(user=user, provider="google", provider_sub=username)
    with capture(execute=True):
        security_alerts.create(user, "new_device")
    token = mail[-1]["text_body"].split("#token=", 1)[1].split()[0]
    assert _post(NOT_ME, {"token": token}, capture).status_code == 200
    return User.objects.get(pk=user.pk), secret, token


@pytest.mark.django_db
def test_after_an_expired_challenge_another_link_signs_in_and_ends_the_matter(
        mail, django_capture_on_commit_callbacks):
    capture = django_capture_on_commit_callbacks
    user, secret, token = _secured("b12-r4-factor", mail, capture)
    first = _post(SIGN_IN, {"sign_in_token": _links(mail)[-1]}, capture)
    assert first.data.get("challenge") and "access" not in first.data
    MFAChallenge.objects.filter(user=user, context__purpose="login").update(
        expires_at=timezone.now() - timedelta(seconds=1))

    assert _post(NOT_ME, {"token": token, "resend_link": True}, capture).status_code == 200
    second = _post(SIGN_IN, {"sign_in_token": _links(mail)[-1]}, capture)
    done = _post("/api/v1/auth/mfa/verify", {
        "challenge": second.data["challenge"], "code": totp(secret, int(timezone.now().timestamp() // 30))}, capture)

    assert done.status_code == 200 and done.data["access"]
    assert _post(NOT_ME, {"token": token, "resend_link": True}, capture).status_code == 400


@pytest.mark.django_db
def test_a_new_link_ends_the_open_challenge(mail, django_capture_on_commit_callbacks):
    capture = django_capture_on_commit_callbacks
    user, secret, token = _secured("b12-r4-open", mail, capture)
    opened = _post(SIGN_IN, {"sign_in_token": _links(mail)[-1]}, capture)
    assert _post(NOT_ME, {"token": token, "resend_link": True}, capture).status_code == 200

    stale = _post("/api/v1/auth/mfa/verify", {
        "challenge": opened.data["challenge"], "code": totp(secret, int(timezone.now().timestamp() // 30))}, capture)

    assert stale.status_code in (400, 401, 403)


@pytest.mark.django_db(transaction=True)  # the answer says what the mail sent after the commit became
def test_three_definite_refusals_then_a_working_provider_sends(
        mail, monkeypatch, django_capture_on_commit_callbacks):
    from apps.integrations.models import EmailLog

    capture = django_capture_on_commit_callbacks
    _, _, token = _secured("b12-r4-outage", mail, capture)
    user = User.objects.get(username="b12-r4-outage")

    def refused(**kwargs):
        return EmailLog.objects.create(
            to_email=kwargs["to_email"], subject="x", event=kwargs["event"], status="failed",
            source_kind=kwargs["source_kind"], source_id=kwargs["source_id"],
            source_metadata={"acceptance": "definite_nonacceptance"})

    MFAChallenge.objects.filter(user=user, context__purpose="sign_in_link").delete()
    security_sign_in_link.create(user, _alert(user))
    monkeypatch.setattr("apps.integrations.dispatch.dispatch_email", refused)
    answers = [_post(NOT_ME, {"token": token, "resend_link": True}, capture) for _ in range(3)]

    assert [answer.status_code for answer in answers] == [200, 200, 200]
    assert answers[-1].data == {"sign_in_link": "failed", "can_resend": True}


def _alert(user):
    from apps.accounts.models import SecurityAlert

    return SecurityAlert.objects.filter(user=user).order_by("pk").values_list("pk", flat=True).first()
