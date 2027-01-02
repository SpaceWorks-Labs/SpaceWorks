"""Staff limited to a unit change only their own unit's signatory slots (decision 2388)."""
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from rest_framework.exceptions import PermissionDenied

from apps.events.certificates import signatory_commands as commands
from apps.events.certificates import signatory_models
from apps.makerspaces.models import MakerspaceMembership

EVENT = SimpleNamespace(pk=7, makerspace_id=3, makerspace=None)
OWN, OUTSIDE, LEFT = 5, 6, 8


class _Reached(Exception):
    """The command got past its guard."""


def _setup(monkeypatch, *, limited, holder):
    monkeypatch.setattr(commands, "_locked", lambda event, actor: event)
    monkeypatch.setattr(commands, "_member", lambda event, pk, actor: SimpleNamespace(pk=pk) if pk else None)
    monkeypatch.setattr(commands, "_signature", lambda event, pk: None)
    monkeypatch.setattr(commands, "approval_required", lambda event: False)
    monkeypatch.setattr(commands, "is_narrowed", lambda *args: limited)
    monkeypatch.setattr(commands, "user_in_scope", lambda actor, space, user, action: user in (OWN, LEFT))
    memberships = Mock()
    memberships.filter.side_effect = lambda **kw: SimpleNamespace(exists=lambda: kw["user_id"] != LEFT)
    monkeypatch.setattr(MakerspaceMembership, "objects", memberships)
    row = None if holder == "empty" else Mock(member_id=holder, version=1)
    rows = Mock()
    rows.select_for_update.return_value.filter.return_value.first.return_value = row
    model = Mock(objects=rows, side_effect=_Reached)
    monkeypatch.setattr(signatory_models, "EventCertificateSignatory", model)
    monkeypatch.setattr(commands, "record", Mock(side_effect=_Reached))
    monkeypatch.setattr(commands, "current_designs", lambda event: [])
    if row is not None:
        row.full_clean.side_effect = _Reached
    return row


def _save(member_id):
    commands.save_signatory.__wrapped__(EVENT, actor=object(), slot=1, name="New", member_id=member_id)


def _remove():
    commands.remove_signatory.__wrapped__(EVENT, actor=object(), slot=1)


def _refused(call):
    with pytest.raises(PermissionDenied) as refused:
        call()
    assert refused.value.detail["code"] == "unit_scope_forbids"


@pytest.mark.parametrize("holder", [OUTSIDE, None, LEFT])
def test_a_slot_not_held_in_the_unit_cannot_be_replaced_or_removed(monkeypatch, holder):
    row = _setup(monkeypatch, limited=True, holder=holder)
    _refused(lambda: _save(OWN))
    _refused(_remove)
    row.save.assert_not_called()
    row.delete.assert_not_called()


@pytest.mark.parametrize("holder,member", [("empty", None), (OWN, None), (OWN, OUTSIDE)])
def test_a_limited_actor_cannot_put_someone_outside_the_unit_in_a_slot(monkeypatch, holder, member):
    _setup(monkeypatch, limited=True, holder=holder)
    _refused(lambda: _save(member))


@pytest.mark.parametrize("limited,holder,member", [
    (True, "empty", OWN), (True, OWN, OWN), (False, OUTSIDE, OWN), (False, None, None)])
def test_an_allowed_change_goes_through(monkeypatch, limited, holder, member):
    _setup(monkeypatch, limited=limited, holder=holder)
    with pytest.raises(_Reached):
        _save(member)
    if holder != "empty":
        with pytest.raises(_Reached):
            _remove()
