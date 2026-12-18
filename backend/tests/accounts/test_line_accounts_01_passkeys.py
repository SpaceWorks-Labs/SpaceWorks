from contextlib import nullcontext
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from apps.accounts.models import User
from apps.accounts.passkeys import assertion, ceremonies, rp_id, services


@pytest.mark.parametrize("origin", ["https://example.test:wrong", "https://[::1", "https://[::1]"])
def test_passkey_origin_refuses_invalid_or_ip_addresses(settings, origin):
    settings.PUBLIC_APP_BASE_URL = "https://[::1]"
    request = SimpleNamespace(headers={"Origin": origin})

    with pytest.raises(rp_id.RpIdUnavailable) as raised:
        rp_id.request_origin_and_rp_id(request)

    assert raised.value.status_code == 400
    assert raised.value.detail["code"] == "rp_id_unavailable"


def test_passkey_ceremony_checks_expiry_after_reading_locked_row(monkeypatch):
    deadline = datetime(2026, 12, 18, tzinfo=UTC)
    row = SimpleNamespace(consumed_at=None, expires_at=deadline, save=Mock())
    clock = deadline - timedelta(seconds=1)

    def first():
        nonlocal clock
        clock = deadline
        return row

    locked = Mock()
    locked.filter.return_value.first.side_effect = first
    monkeypatch.setattr(ceremonies.WebAuthnCeremony.objects, "select_for_update", lambda: locked)
    monkeypatch.setattr(ceremonies.transaction, "atomic", nullcontext)
    monkeypatch.setattr(ceremonies.timezone, "now", lambda: clock)

    with pytest.raises(ceremonies.PasskeyFailed) as raised:
        ceremonies.consume("ceremony", "login", origin="https://example.test")

    assert raised.value.status_code == 400
    assert raised.value.detail["code"] == "passkey_failed"
    row.save.assert_not_called()


@pytest.mark.parametrize("values, expected", [
    (3, []), ({"usb": True}, []), ([None, {}, "usb", "usb", "internal"], ["internal", "usb"]),
])
def test_passkey_transports_keep_only_recognized_list_entries(values, expected):
    assert services._transports({"response": {"transports": values}}) == expected


def test_sign_in_requires_the_verified_passkey_to_still_exist(monkeypatch):
    user = SimpleNamespace(pk=1)
    verified = SimpleNamespace(user_id=user.pk, pk=2)
    locked_users = Mock()
    locked_users.filter.return_value.first.return_value = user
    key_rows = Mock()
    key_rows.exists.return_value = False
    lock_users = Mock(return_value=locked_users)
    filter_keys = Mock(return_value=key_rows)
    monkeypatch.setattr(User.objects, "select_for_update", lock_users)
    monkeypatch.setattr(ceremonies.WebAuthnCredential.objects, "filter", filter_keys)
    monkeypatch.setattr(assertion, "_may_sign_in", lambda user: True)

    with pytest.raises(ceremonies.PasskeyFailed) as raised:
        assertion._lock_passkey_sign_in(verified)

    assert raised.value.status_code == 400
    assert raised.value.detail["code"] == "passkey_failed"
    lock_users.assert_called_once_with(no_key=True)
    filter_keys.assert_called_once_with(pk=verified.pk, user=user)
