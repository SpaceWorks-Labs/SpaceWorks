"""A claim refused because the space is frozen says nothing about the place, so no note is written."""
import pytest

from apps.events import orders_seating
from apps.space_controls.errors import SpaceReadOnly, SpaceSuspended
from apps.tenant_migration.gate_errors import SourceMigrationGateClosed, SourceMigrationGateUnavailable


@pytest.mark.parametrize("refusal", [
    SpaceReadOnly(), SpaceSuspended(), SourceMigrationGateClosed("moving"), SourceMigrationGateUnavailable("unknown")])
def test_a_frozen_space_is_not_noted_on_the_seat(refusal, monkeypatch):
    noted = []
    monkeypatch.setattr(orders_seating, "_note", lambda *args, **kwargs: noted.append(kwargs))
    with pytest.raises(type(refusal)):
        with orders_seating.noting_problem(None, None):
            raise refusal
    assert not noted
