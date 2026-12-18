"""Resend must stop when the login challenge's credential snapshot is stale."""

import pytest
from django.test import RequestFactory

from apps.accounts import login_code_flow, mfa_challenges
from apps.accounts.login_security_contract import LOGIN_CODE_INVALID, PURPOSE_RISK
from apps.accounts.models import User
from apps.accounts.models_mfa import MFAChallenge


@pytest.mark.django_db
def test_resend_refuses_a_stale_risk_challenge():
    user = User.objects.create_user(username="login-code-person", email="login-code@example.test")
    origin = "https://member.example.test"
    challenge = mfa_challenges.start(user, context={"surface": "member", "origin": origin}, purpose=PURPOSE_RISK)
    stored = MFAChallenge.objects.get(user=user)
    User.objects.filter(pk=user.pk).update(credential_generation=user.credential_generation + 1)

    with pytest.raises(login_code_flow.LoginCodeRefused) as caught:
        login_code_flow.resend(challenge["challenge"], RequestFactory().post("/", HTTP_ORIGIN=origin))

    assert (caught.value.status_code, str(caught.value.detail["code"])) == (400, LOGIN_CODE_INVALID)
    assert MFAChallenge.objects.get(pk=stored.pk).context == stored.context
