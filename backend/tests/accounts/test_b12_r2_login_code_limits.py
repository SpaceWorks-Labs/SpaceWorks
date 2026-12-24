"""Round 2 F7: the unusual-sign-in code has an hourly mail limit and a lasting wrong-code alert."""

from types import SimpleNamespace

import pytest
from rest_framework.exceptions import AuthenticationFailed
from rest_framework.test import APIClient

from apps.accounts import login_code_flow
from apps.accounts.models_mfa import MFAChallenge
from tests.accounts.login_risk_helpers import ORIGIN, login, mail, person  # noqa: F401


@pytest.mark.parametrize("sent,refused", [(0, False), (9, False), (10, True)])
def test_the_eleventh_new_code_in_an_hour_is_refused(monkeypatch, sent, refused):
    monkeypatch.setattr(MFAChallenge.objects, "filter",
                        lambda **_: SimpleNamespace(count=lambda: sent))
    monkeypatch.setattr("apps.accounts.password_reset_crypto.credential_fingerprint", lambda user, email: "now")
    if not refused:
        return login_code_flow.assert_mail_budget(SimpleNamespace(pk=1, email=""))
    with pytest.raises(AuthenticationFailed) as raised:
        login_code_flow.assert_mail_budget(SimpleNamespace(pk=1, email=""))
    assert str(raised.value.detail["code"]) == "login_code_limit"


@pytest.mark.django_db
def test_eleven_sign_ins_send_at_most_ten_codes_and_the_last_gets_no_session(
        mail, django_capture_on_commit_callbacks):
    from django.core.cache import cache
    user = person("b12-codes")
    answers = []
    for _ in range(11):
        cache.clear()  # the per-IP limit is not what is under test
        with django_capture_on_commit_callbacks(execute=True):
            answers.append(login(APIClient(), user))

    assert len([item for item in mail if item["event"] == "security_login_code"]) == 10
    assert answers[-1].data["code"] == "login_code_limit" and "access" not in answers[-1].data


@pytest.mark.django_db
def test_a_password_reset_lifts_the_code_limit(mail, django_capture_on_commit_callbacks):
    from django.core.cache import cache
    user = person("b12-codes-reset")
    for _ in range(10):
        cache.clear()
        with django_capture_on_commit_callbacks(execute=True):
            login(APIClient(), user)
    user.set_password("risk-pass-456!")
    user.save(update_fields=["password"])
    cache.clear()

    with django_capture_on_commit_callbacks(execute=True):
        answer = APIClient().post("/api/v1/auth/login", {"username": user.username, "password": "risk-pass-456!"},
                                  format="json", HTTP_ORIGIN=ORIGIN)

    assert answer.data.get("code") != "login_code_limit"
    assert len([item for item in mail if item["event"] == "security_login_code"]) == 11


@pytest.mark.django_db
def test_twenty_wrong_codes_raise_one_alert_and_a_sign_in_starts_the_count_again(monkeypatch):
    from apps.accounts import audit_events, security_alerts

    alerts = []
    monkeypatch.setattr(security_alerts, "account_locked", lambda user, **_: alerts.append(user.pk))
    user = person("b12-wrong")

    def wrong(times):
        for _ in range(times):
            audit_events.record_auth_event(user, "auth.login_code_failed", target=user)
            login_code_flow.note_wrong_code(user)

    wrong(19)
    assert alerts == []
    wrong(1)
    assert alerts == [user.pk]
    audit_events.record_auth_event(user, "auth.mfa_verified", target=user)
    wrong(19)
    assert alerts == [user.pk]
