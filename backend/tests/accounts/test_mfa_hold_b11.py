"""B11 F3: the consecutive wrong-code cap, without a database."""

from datetime import timedelta
from types import SimpleNamespace

import pytest
from django.utils import timezone

from apps.accounts import mfa_hold, security_alerts


@pytest.fixture
def effects(monkeypatch):
    seen = {"audits": [], "alerts": []}
    monkeypatch.setattr(mfa_hold.audit_events, "record_auth_event",
                        lambda actor, action, **kwargs: seen["audits"].append((action, kwargs.get("meta"))))
    monkeypatch.setattr(security_alerts, "account_locked", lambda user, **_: seen["alerts"].append(user))
    return seen


def credential():
    return SimpleNamespace(user="person", failed_attempts=0, held_until=None, save=lambda **kwargs: None)


def test_the_limit_starts_a_temporary_hold_with_one_alert(effects):
    row = credential()
    for _ in range(mfa_hold.FAILURE_LIMIT - 1):
        assert mfa_hold.counted(row, False) is False
    assert not mfa_hold.held(row) and not effects["alerts"]
    mfa_hold.counted(row, False)
    assert mfa_hold.held(row) and effects["alerts"] == ["person"]
    assert effects["audits"][0][1]["held_until"] == row.held_until.isoformat()
    until = row.held_until
    mfa_hold.counted(row, False)  # refusals during the hold never extend it
    assert row.held_until == until and len(effects["alerts"]) == 1


def test_after_the_hold_ten_wrong_codes_hold_again_and_a_correct_one_resets(effects):
    row = credential()
    row.failed_attempts, row.held_until = mfa_hold.FAILURE_LIMIT, timezone.now() - timedelta(seconds=1)
    assert not mfa_hold.held(row)
    mfa_hold.counted(row, False)
    assert not mfa_hold.held(row) and not effects["alerts"]  # one mistyped code (decision 2244)
    for _ in range(8):
        mfa_hold.counted(row, False)
    assert not mfa_hold.held(row)
    mfa_hold.counted(row, False)
    assert mfa_hold.held(row) and len(effects["alerts"]) == 1
    assert mfa_hold.counted(row, True) is True
    assert row.failed_attempts == 0 and row.held_until is None
