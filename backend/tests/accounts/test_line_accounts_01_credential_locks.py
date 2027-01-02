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


def test_two_accounts_are_locked_after_the_invitations_and_by_ascending_id(monkeypatch):
    """The merge locks both people in one statement, so two merges of the same pair cannot deadlock (AC-F1)."""
    order = []
    source, survivor = Mock(pk=9), Mock(pk=3)

    def locked(name, rows):
        manager = Mock()

        def filter_(**lookup):
            order.append((name, lookup))
            return Mock(order_by=lambda *fields: order.append((name, fields)) or rows)
        manager.filter = filter_
        return Mock(return_value=manager)

    monkeypatch.setattr(StaffInvitation.objects, "select_for_update", locked("invitations", []))
    monkeypatch.setattr(User.objects, "select_for_update", locked("users", [survivor, source]))

    assert lock_credentials(source, extra_user_ids=(survivor.pk,)) is source
    assert order == [("invitations", {"account_id": 9}), ("invitations", ("pk",)),
                     ("users", {"pk__in": {9, 3}}), ("users", ("pk",))]
