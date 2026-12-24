"""Round 2 F7: the unusual-sign-in code has an hourly mail limit and a lasting wrong-code alert."""

from types import SimpleNamespace

import pytest
from rest_framework.exceptions import AuthenticationFailed
from rest_framework.test import APIClient

from apps.accounts import login_code_flow
from apps.accounts.models_mfa import MFAChallenge
from tests.accounts.login_risk_helpers import login, mail, person  # noqa: F401


@pytest.mark.parametrize("sent,refused", [(0, False), (9, False), (10, True)])
def test_the_eleventh_new_code_in_an_hour_is_refused(monkeypatch, sent, refused):
    monkeypatch.setattr(MFAChallenge.objects, "filter",
                        lambda **_: SimpleNamespace(count=lambda: sent))
    if not refused:
        return login_code_flow.assert_mail_budget(SimpleNamespace(pk=1))
    with pytest.raises(AuthenticationFailed) as raised:
        login_code_flow.assert_mail_budget(SimpleNamespace(pk=1))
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
