"""Showing a station PIN locks the staff account no stronger than the authority check that ran before it."""
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from rest_framework.exceptions import PermissionDenied

from apps.makerspaces import station_credentials


@pytest.fixture
def account(monkeypatch):
    credential = SimpleNamespace(pin_ciphertext="sealed")
    credentials, users = MagicMock(), MagicMock()
    credentials.objects.select_for_update.return_value.filter.return_value.first.return_value = credential
    principal = users.objects.select_for_update.return_value.get.return_value
    principal.has_usable_password.return_value = True
    principal.check_password.side_effect = lambda password: password == "right"
    monkeypatch.setattr(station_credentials, "StationCredential", credentials)
    monkeypatch.setattr(station_credentials, "User", users)
    monkeypatch.setattr(station_credentials, "decrypt_pin", lambda sealed: "123456")
    return users


def reveal(password):
    # The undecorated body: the transaction needs a database, the lock request does not.
    return station_credentials.reveal.__wrapped__(
        SimpleNamespace(pk=1), actor=SimpleNamespace(pk=7), current_password=password)


def test_the_account_lock_is_not_raised_above_the_authority_lock(account):
    _credential, pin = reveal("right")

    assert pin == "123456"
    account.objects.select_for_update.assert_called_once_with(no_key=True)
    account.objects.select_for_update.return_value.get.assert_called_once_with(pk=7)


def test_a_wrong_password_still_shows_no_pin(account):
    with pytest.raises(PermissionDenied):
        reveal("wrong")
