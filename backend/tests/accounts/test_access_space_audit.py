"""persona-fx-setup F10: a platform restriction is visible in the log of each space the person belongs to."""
from types import SimpleNamespace

import pytest

from apps.accounts import staff_account_lifecycle as lifecycle
from apps.accounts.models import User
from apps.audit.models import AuditLog
from apps.makerspaces.models import MakerspaceMembership
from tests.return_helpers import authenticated_client, make_space, make_user


@pytest.mark.parametrize("now, action", [("restricted", "user.access_restricted"), ("active", "user.access_restored")])
def test_each_space_gets_one_row_without_the_reason(monkeypatch, now, action):
    rows = []
    monkeypatch.setattr(lifecycle, "record", lambda actor, name, **fields: rows.append((name, fields)))
    one, two = SimpleNamespace(pk=1), SimpleNamespace(pk=2)
    user = User(pk=9, access_status=now, restriction_reason="Owes money at another space")
    lifecycle.record_in_spaces("root", user, "suspended", one, two, SimpleNamespace(pk=1))
    assert [(name, row["makerspace"].pk) for name, row in rows] == [(action, 1), (action, 2)]
    assert all(row["target"] is user and row["meta"] == {"from": "suspended", "to": now} for _, row in rows)


def test_the_control_panel_action_writes_the_space_rows_too(monkeypatch):
    from contextlib import nullcontext

    from apps.accounts import admin as account_admin
    from apps.card_designs import staff_card_hooks
    rows, one, two = [], SimpleNamespace(pk=1), SimpleNamespace(pk=2)
    user = User(pk=9, username="dana", account_kind="member", access_status="active")
    user.save = lambda **_: None
    monkeypatch.setattr(account_admin, "lock_standing", lambda pk: nullcontext((user, [one], [two])))
    monkeypatch.setattr(account_admin.audit, "record", lambda *args, **fields: None)
    monkeypatch.setattr(lifecycle, "record", lambda actor, name, **fields: rows.append((name, fields["makerspace"].pk)))
    monkeypatch.setattr(account_admin, "refuse_anonymous_requester_access_mutation", lambda _: None)
    monkeypatch.setattr(account_admin, "refuse_suspension", lambda *_: None)
    monkeypatch.setattr(staff_card_hooks, "after_user_access_changed", lambda *_: None)
    page = SimpleNamespace(message_user=lambda *_, **__: None, _refuse_lifecycle_bulk=lambda _: None)
    request = SimpleNamespace(user="root", POST={"apply": "1", "status": "suspended", "reason": "Private note"})
    account_admin.UserAdmin.restrict_access(page, request, [user])
    assert rows == [("user.access_restricted", 1), ("user.access_restricted", 2)]


@pytest.mark.django_db
def test_restrict_and_restore_reach_every_space_of_the_person():
    root = make_user("f10-root", role=User.Role.SUPERADMIN)
    person, one, two, other = make_user("f10-person"), make_space("f10-one"), make_space("f10-two"), make_space("f10-other")
    for space in (one, two):
        MakerspaceMembership.objects.create(user=person, makerspace=space, status="active")
    client = authenticated_client(root)
    assert client.post(f"/api/v1/admin/users/{person.pk}/restrict", {"reason": "Private note", "status": "restricted"},
                       format="json").status_code == 200
    assert client.post(f"/api/v1/admin/users/{person.pk}/restore-access").status_code == 200
    for action in ("user.access_restricted", "user.access_restored"):
        rows = AuditLog.objects.filter(action=action, target_id=str(person.pk))
        assert set(rows.values_list("makerspace_id", flat=True)) == {None, one.pk, two.pk}
        assert not any("reason" in str(row.meta) for row in rows.exclude(makerspace=None))
    assert not AuditLog.objects.filter(makerspace=other, action__startswith="user.").exists()
