"""Round 11 lane qz (decision 760), shape "source-gate lease": a stored ``lease_expires_at`` instant.

Contract, from the code's own docstrings: a gate lease is LIVE strictly before ``lease_expires_at`` (a call AT
the instant is refused, ``<= now``), except ``recover_expired`` which treats the lease as still live AT the
instant (``>= now`` refuses) and recovers one microsecond later. All are absolute instants, so the boundary is
one microsecond at the New York day end and never a local day. Every witness resets the persisted gate before
each probe because an accepted call renews or closes it.
"""
from datetime import timedelta
from types import SimpleNamespace as NS
from uuid import uuid4

from django.conf import settings

from tests.census.adapters.d04_probes import EDGE, Entry, register
from tests.census.adapters.d04_world import seed_world

OK, NO = "ok", "refused"


def gate_model():
    from apps.tenant_migration.models_source_gate import SourceMigrationGate
    return SourceMigrationGate


def errors():
    from apps.tenant_migration import gate_errors as e
    return (e.SourceMigrationOwnershipError, e.SourceMigrationRecoveryError, e.SourceMigrationGateClosed)


def prepare(state):
    def build(case):
        world, owner = seed_world(case.now), uuid4()
        start, end = case.bounds
        gate_model().objects.create(makerspace=world.space, state=state, owner_id=owner, fencing_token=1,
                                    actor=world.actor, heartbeat_at=start, lease_expires_at=end,
                                    presign_drain_until=start)
        return NS(world=world, space=world.space, owner=owner, state=state, start=start, end=end)
    return build


def reset(ctx):
    gate_model().objects.filter(pk=ctx.space.pk).update(
        state=ctx.state, owner_id=ctx.owner, fencing_token=1, lease_expires_at=ctx.end, heartbeat_at=ctx.start, reopened_at=None,
        purpose="migration")


def row(ctx):
    return gate_model().objects.get(pk=ctx.space.pk)


def require_live_owner(invoke, ctx, at):
    return invoke(row(ctx), ctx.owner, 1, at)


def heartbeat(invoke, ctx, at):
    from apps.tenant_migration.source_gate import GateLease
    return invoke(GateLease(ctx.space.pk, ctx.owner, 1, ctx.state, ctx.end), now=at)


def heartbeat_after(ctx, at, outcome, value):
    if outcome == OK:  # the renewal is one lease length from the call, an elapsed duration
        assert row(ctx).lease_expires_at == at + timedelta(seconds=settings.TENANT_MIGRATION_GATE_LEASE_SECONDS)
    else:
        assert row(ctx).lease_expires_at == ctx.end


def migrate_out(invoke, ctx, at):
    return invoke(ctx.space.pk, ctx.owner, 1)


def migrate_after(ctx, at, outcome, value):
    assert (row(ctx).state == "migrated_out") is (outcome == OK)


def recover(invoke, ctx, at):
    return invoke(ctx.space, ctx.world.actor, now=at)


def recover_after(ctx, at, outcome, value):
    assert (row(ctx).state == "open") is (outcome == OK)  # an orphaned gate reopens only once the lease is dead


def claim(invoke, ctx, at):
    return invoke(ctx.space, ctx.world.actor, owner_id=ctx.owner, fencing_token=1, now=at)


def assert_state(invoke, ctx, at):
    from apps.tenant_migration import gate_runtime
    token = gate_runtime._archive_authority.set((ctx.space.pk, ctx.owner, 1))
    try:
        return invoke(ctx.space.pk)
    finally:
        gate_runtime._archive_authority.reset(token)


def table():
    live_then_dead, dead_then_live = (OK, NO, NO), (NO, NO, OK)
    return (
        Entry("tenant_migration.source_gate", "_require_live_owner", prepare("quiesced"), reset,
              require_live_owner, live_then_dead, errors()),
        Entry("tenant_migration.source_gate", "heartbeat", prepare("draining"), reset, heartbeat,
              live_then_dead, errors(), after=heartbeat_after),
        Entry("tenant_migration.source_gate", "mark_migrated_out", prepare("quiesced"), reset, migrate_out,
              live_then_dead, errors(), after=migrate_after),
        Entry("tenant_migration.source_gate", "recover_expired", prepare("draining"), reset, recover,
              dead_then_live, errors(), after=recover_after),
        Entry("tenant_migration.source_gate", "claim", prepare("draining"), reset, claim,
              live_then_dead, errors()),
        Entry("tenant_migration.gate_runtime", "_assert_source_gate_state", prepare("quiesced"), reset,
              assert_state, live_then_dead, errors()),
    )


CASES, DATABASE_CASES = register(table())
