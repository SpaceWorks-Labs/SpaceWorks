"""Credential writers get the missing-account exception from the locked snapshot."""

from unittest.mock import Mock

import pytest

from apps.accounts.credential_locks import lock_credentials
from apps.accounts.models import StaffInvitation, User


def test_missing_locked_account_raises_user_does_not_exist(monkeypatch):
    invitations = Mock()
    invitations.filter.return_value.order_by.return_value = []
    users = Mock()
    users.filter.return_value.order_by.return_value = []
    monkeypatch.setattr(StaffInvitation.objects, "select_for_update", Mock(return_value=invitations))
    monkeypatch.setattr(User.objects, "select_for_update", Mock(return_value=users))
    monkeypatch.setattr(User.objects, "values", Mock())

    with pytest.raises(User.DoesNotExist):
        lock_credentials(1)
