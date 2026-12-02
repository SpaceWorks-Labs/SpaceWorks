"""D01 generated HTTP boundary executor.

For a mount with a reviewed service effect (D09 registry) this sends EVERY declared-field boundary of the shared
D01 factory (`d01_factory.prepare` + `BoundaryAdapter.mutations`) through the real HTTP client of BOTH transports:
  * decoder-refused boundary -> 400, the exact field error codes the serializer predicts, and an unchanged
    whole-database snapshot (every product table and the audit log);
  * decoder-accepted boundary -> the declared service effect (exact tables, audit rows, persisted field values
    and scope on the changed row) or a typed 4xx refusal with an unchanged snapshot;
  * baseline body -> the exact declared effect; denials and gates reuse the D09 oracles.
A mount is credited ONLY by `credited()` from the executed outcome set; nothing is enrolled statically.
"""
import json
from dataclasses import replace
from types import SimpleNamespace

from django.core.cache import cache
from django.core.serializers.json import DjangoJSONEncoder
from rest_framework.exceptions import ValidationError

from tests.census.adapters.d01_factory import prepare
from tests.census.adapters.d09_crud import field_codes
from tests.census.generated_http_census_D09 import committed
from tests.census.generated_inventory_census_D09 import CLIENTS, PROVEN, client_join
from tests.census.generated_proofs_census_D11 import prove_gates
from tests.census.generated_service_http_census_D09 import (
    assert_effect, assert_untouched, prove_denials, resolved, state,
)
from tests.census.generated_source_census_D11 import SourceGap


def send(client, method, url, body):
    """Like the D09 sender, but encodes dates/decimals the way the DRF JSON renderer does."""
    committed()
    cache.clear()
    data = json.dumps(body, cls=DjangoJSONEncoder, ensure_ascii=False).encode("utf-8")
    return client.generic(method, url, data, content_type="application/json")


def leaves(value):
    if isinstance(value, dict):
        return {leaf for item in value.values() for leaf in leaves(item)}
    if isinstance(value, list):
        return {leaf for item in value for leaf in leaves(item)}
    return {value}


def service_world(plan, base):
    """Same principals as the D09 service executor: staff drives staff mounts, an active member the member ones."""
    from tests.census.adapters.d09_member_world import member_world

    if plan.principal.kind not in {"member", "owner_object", "staff"}:
        raise SourceGap(f"{plan.principal.kind} service mounts need their own denial world")
    world = member_world(base)
    if plan.principal.kind == "staff":
        world.member, world.member_clients = world.actor, world.clients
        world.actor, world.clients = base.actor, base.clients
    return world


def refusal_codes(adapter, body):
    """The serializer's own predicted codes for this body, or None when the decoder accepts it."""
    try:
        adapter.validate(body)
    except ValidationError as error:
        assert error.get_codes(), "serializer refused without a typed code"
        return error.get_codes()
    return None


def prove_mutation(plan, world, adapter, mutation, lenient):
    path, case, body = mutation
    codes = refusal_codes(adapter, body)
    before = state(plan.effect)
    response = send(world.clients[adapter.transport], adapter.operation.method, adapter.url, body)
    label = f"{'.'.join(map(str, path))}:{case.label}"
    if codes is not None:
        assert response.status_code == 400, (label, response.status_code, response.data)
        assert field_codes(response.data) == codes, (label, response.data)
        if case.code is not None:
            assert leaves(codes) & set((case.code,) if isinstance(case.code, str) else case.code), (label, codes)
        assert_untouched(plan.effect, before)
    elif 200 <= response.status_code < 300:
        assert_effect(lenient, world, body, before, response, False)
    else:
        assert 400 <= response.status_code < 500 and response.data is not None, (label, response.status_code, response.data)
        assert_untouched(plan.effect, before)
    return label


def prove_boundaries(operation, plan, base, transport):
    """Every declared-field boundary of ONE mount through ONE real client; returns the executed labels."""
    from tests.census.adapters.d10_factory import PreparedRequest

    if plan.schema is None:
        raise SourceGap(f"{operation.key}: bodyless mount has no declared field boundary")
    world = service_world(plan, base)
    for client in (*world.clients.values(), *world.outsider_clients.values()):
        probe = client.get(resolve_me())
        assert probe.status_code == 200, probe.data
    effect = plan.effect
    bindings = effect.setup(world) if effect.setup else {}
    values = {key: resolved(value, world) for key, value in effect.values.items()}
    adapter = prepare(operation, world, transport=transport, bindings=bindings, values=values)
    # A repeated accepted boundary may leave the stored row equal to the declared values (audit still required).
    lenient = replace(plan, effect=replace(effect, idempotent=True))
    prepared = PreparedRequest(SimpleNamespace(client=world.clients[transport]), operation.method, adapter.url,
                               adapter.body, adapter.schema)
    before = state(effect)
    assert_effect(plan, world, adapter.body, before, send(world.clients[transport], operation.method, adapter.url,
                                                         adapter.body), True)
    prove_denials(plan, world, transport, prepared)
    if plan.gates:
        prove_gates(plan, SimpleNamespace(prepared=prepared), world)
    executed = [prove_mutation(lenient, world, adapter, mutation, lenient) for mutation in adapter.mutations()]
    if not executed:
        raise SourceGap(f"{operation.key}: the shared factory produced no declared-field boundary")
    return executed


def resolve_me():
    from django.urls import reverse

    return reverse("auth-me")


def execute_boundaries(candidates, record_property=None):
    """Run the generator over `candidates`; returns (credited keys, per-mount gap reasons, executed boundary counts)."""
    from tests.census.adapters.d09_factory import seeded_world
    from tests.census.adapters.d09_worlds import DomainWorlds
    from tests.census.generated_execution_census_D09 import source_inventory

    plans, gaps = source_inventory(tuple(candidates))
    plans = {key: pair for key, pair in plans.items() if pair[1].schema is not None and hasattr(pair[1], "effect")}
    outcomes = {key: {client: "boundaries not executed" for client in CLIENTS} for key in plans}
    counts, failures = {}, {}
    for key, (operation, plan) in plans.items():
        for transport in CLIENTS:
            try:
                committed()
                world = DomainWorlds(seeded_world()).for_operation(operation)
                counts[(key, transport)] = len(prove_boundaries(operation, plan, world, transport))
            except SourceGap as error:
                outcomes[key][transport] = "construction: " + str(error)
            except Exception as error:  # noqa: BLE001 - keep every later mount; the caller asserts failures == {}
                outcomes[key][transport] = detail = f"{type(error).__name__}: {str(error) or 'assertion failed'}"
                failures[(key, transport)] = detail
            else:
                outcomes[key][transport] = PROVEN
    proven, named = client_join(plans, {}, outcomes)
    if record_property:
        record_property("D01_generated_boundary_credited", len(proven))
        record_property("D01_generated_boundary_executed", sum(counts.values()))
    return proven, {**gaps, **named}, failures, counts
