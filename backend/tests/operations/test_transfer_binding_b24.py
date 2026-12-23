"""F1 (backend-B24): a stock transfer binds exactly its two spaces, after the actor is authorised in both."""
from contextlib import nullcontext
from types import SimpleNamespace

import pytest
from rest_framework.exceptions import NotFound

from apps.accounts import rbac
from apps.operations import services_transfers
from apps.tenant_rls.context import current, tenant_context


class Reached(Exception):
    pass


@pytest.fixture
def seen(monkeypatch):
    """Stop at the first lock and record the binding it runs under and what was authorised before it."""
    calls = SimpleNamespace(authorised=[], refused=set(), binding=None)

    def can(actor, action, makerspace_id=None):
        assert current().scope == {1}, "authorise before the scope is widened"
        calls.authorised.append((action, makerspace_id))
        return makerspace_id not in calls.refused

    def lock(ids, **kwargs):
        calls.binding = current()
        raise Reached

    monkeypatch.setattr(services_transfers.rbac, "can", can)
    monkeypatch.setattr(services_transfers.rbac, "scope_by_action", lambda *args, **kwargs: None)
    monkeypatch.setattr(services_transfers, "lock_makerspace_rows", lock)
    monkeypatch.setattr(services_transfers.transaction, "atomic", nullcontext)
    return calls


def transfer(destination):
    with tenant_context(1, label="stock-transfers"):
        try:
            services_transfers.apply_stock_transfer(
                SimpleNamespace(pk=9), SimpleNamespace(pk=1, id=1), {"destination_makerspace_id": destination})
        finally:
            assert current().scope == {1}, "the wider scope ends with the transfer"


def test_a_cross_space_transfer_binds_exactly_both_spaces(seen):
    with pytest.raises(Reached):
        transfer(2)
    assert (seen.binding.scope, seen.binding.capability) == ({1, 2}, "")
    assert sorted(seen.authorised) == [(rbac.Action.TRANSFER_STOCK, 1), (rbac.Action.TRANSFER_STOCK, 2)]


def test_a_move_inside_one_space_never_widens(seen):
    with pytest.raises(Reached):
        transfer(None)
    assert seen.binding.scope == {1}
    assert seen.authorised == [(rbac.Action.EDIT_INVENTORY, 1)]


@pytest.mark.parametrize("refused", [1, 2])
def test_an_actor_missing_either_space_never_widens(seen, refused):
    seen.refused.add(refused)
    with pytest.raises(NotFound):
        transfer(2)
    assert seen.binding is None
