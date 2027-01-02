"""Handle writers own short setup transactions; HTTP starts after their commit."""
from types import SimpleNamespace

import pytest
from django.db import connection

from apps.audit.models import AuditLog
from apps.makerspaces.models import PublicHandle
from apps.makerspaces import public_profile_handles as handles
from tests.census.adapters.d09_factory import seeded_world
from tests.census.adapters.d09_worlds import DomainWorlds
from tests.census.adapters.serializer_factory_D06 import World
from tests.census.fixtures_census_D02 import no_network, seed_context  # noqa: F401
from tests.census.gate_guard_census_D13 import assert_no_gate_locks

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_api_contract]


@pytest.mark.parametrize("kind", ["ordinary", "programme"])
def test_handle_claim_runs_atomically_and_returns_to_committed_setup(kind, monkeypatch):
    original = handles.claim_for_signup
    calls = []

    def observed(actor, *args, **kwargs):
        calls.append((connection.in_atomic_block, connection.get_autocommit(), actor.pk))
        return original(actor, *args, **kwargs)

    monkeypatch.setattr(handles, "claim_for_signup", observed)
    with seed_context(transactional=True):
        assert connection.get_autocommit() is True
        assert connection.in_atomic_block is False
        previous = set(AuditLog.objects.values_list("pk", flat=True))
        if kind == "ordinary":
            world = seeded_world()
        else:
            # Isolate D09's programme selection from the shared D02 programme
            # graph. The user, handle writer and all database guards stay real.
            from tests.census.adapters import d02_dispatch
            from apps.accounts.programme_route_catalog import BY_NAME

            name = "events-programme-member-application-detail"
            assert BY_NAME[name][1] == "event"
            monkeypatch.setattr(d02_dispatch, "seeded_world", World.seed)
            domains = DomainWorlds(None)
            op = SimpleNamespace(name=name)
            world = domains.for_operation(op)
            assert domains.for_operation(op) is world  # Reuse never reclaims.
        assert calls == [(True, False, world.actor.pk)]
        assert connection.get_autocommit() is True
        assert connection.in_atomic_block is False
        assert_no_gate_locks()
        claim = PublicHandle.objects.get(user=world.actor)
        assert claim.handle != ""
        emitted = AuditLog.objects.exclude(pk__in=previous).filter(action="member.public_handle_claimed")
        assert list(emitted.values_list("actor_id", "target_type", "target_id")) == [
            (world.actor.pk, world.actor._meta.label_lower, str(world.actor.pk))]
