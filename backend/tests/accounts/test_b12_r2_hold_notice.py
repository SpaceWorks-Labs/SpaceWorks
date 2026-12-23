"""A person on a second-factor hold is told so (backend-B11/B12 round 2, F1)."""

from datetime import timedelta
from types import SimpleNamespace

import pytest
from django.utils import timezone

from apps.accounts import mfa_hold, security_alerts


def _row(hours):
    return SimpleNamespace(held_until=timezone.now() + timedelta(hours=hours))


@pytest.mark.parametrize("code", ["000000", "123456"])
def test_an_authenticator_code_during_a_hold_is_answered_mfa_held(code):
    row = _row(5)
    refusal = mfa_hold.refusal(row, None, code)

    assert str(refusal.detail["code"]) == "mfa_held"
    assert str(refusal.detail["held_until"]) == row.held_until.isoformat()
    assert "change your password" in str(refusal.detail["detail"])


def test_no_notice_without_a_hold_or_for_the_ways_that_still_work():
    assert mfa_hold.refusal(_row(-1), None, "000000") is None
    assert mfa_hold.refusal(_row(5), "recovery", "000000") is None
    assert mfa_hold.refusal(_row(5), "passkey", "000000") is None
    assert mfa_hold.refusal(_row(5), None, "") is None


@pytest.mark.django_db
def test_the_first_hold_alert_is_sent_after_an_ordinary_lockout_alert(django_user_model):
    from apps.accounts.models import SecurityAlert

    user = django_user_model.objects.create_user(
        username="held", email="held@example.test", password="x-Pass-9-long",
        email_verified_at=timezone.now())
    security_alerts.account_locked(user)
    before = SecurityAlert.objects.filter(user=user).count()
    security_alerts.account_locked(user)
    assert SecurityAlert.objects.filter(user=user).count() == before

    security_alerts.account_locked(user, hold=True)
    assert SecurityAlert.objects.filter(user=user).count() == before + 1
