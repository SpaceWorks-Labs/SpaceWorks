"""Shared building blocks of the D07 inventory probes (worlds, the admitted HOME control, the two refusals)."""
from django.db import transaction

from tests.census.adapters.d07_factory import from_objects
from tests.census.inventory_census_D07 import answer, send


def worlds(object_world):
    """[home, away] worlds over the object census's fixture recipes (the same construction as test_objects)."""
    return [from_objects(tenant, object_world.rows[tenant.pk]["makerspaces.MakerspaceMembership"].user,
                         object_world.rows[tenant.pk], object_world.clients)
            for tenant in (object_world.home, object_world.away)]


def admitted(op, client, prepared):
    """The prepared HOME request must be admitted (declared success) inside a rolled-back savepoint.

    A foreign/missing equality proves nothing if the identical local request is itself refused before the
    selector is resolved (review R1 finding 3). Writes made here are rolled back."""
    from tests.census.assertions_census_D07 import require_success, rollback_block, success_contract
    contract = success_contract(op)
    with rollback_block():
        response = send(client, op, body=prepared.body, bindings=prepared.bindings, query=prepared.query)
        transaction.set_rollback(True)
    return require_success(op, response, contract)


def early(op):
    """True when the route answers before the tenant/object is consulted (platform-only, signed feeds ...)."""
    from tests.census.oracles_census_D07 import early_answer
    return early_answer(op) is not None


def platform_only(op):
    from tests.census.test_objects_census_D07 import platform_only as decided
    return decided(op)


def refusal_pair(responses):
    """Both refusals are the SAME typed refusal: status and code and body (no existence oracle)."""
    first, second = responses
    return answer(first) == answer(second) and first.data == second.data


def is_refusal(response):
    return 400 <= response.status_code < 500


def id_probe(op, field, model, transport, object_world, *, where="body"):
    """Foreign and missing value of ONE request input (a body field or a query key) of a valid local command.

    Returns `(responses, prepared)`; `responses` is [foreign, missing]. The unhinted HOME request is admitted first, no
    domain write may happen and no seeded row may change. The caller asserts the decided answer (a lane's own test).
    First used by the lanes for obligation 2/3/4 (relation fields, scalar request-id reads); the slot probe is the tested twin.
    """
    from tests.census.adapters.d07_factory import prepare
    from tests.census.adapters.d07_models import local_row
    from tests.census.guard_census_D07 import domain_audit_count, no_domain_writes
    from tests.census.inventory_census_D07 import MISSING

    home, away = worlds(object_world)
    client = object_world.clients[transport]
    local, foreign = local_row(model, home), local_row(model, away)
    prepared = prepare(op, home, transport=transport, values={field: local.pk} if where == "body" else None)
    if where == "query":
        prepared.query = {**(prepared.query or {}), field: local.pk}
    if not platform_only(op) and not early(op):
        admitted(op, client, prepared)

    def retained():
        return ([type(row)._base_manager.filter(pk=row.pk).values().get()
                 for world in (home, away) for row in world.objects.values()], domain_audit_count())

    before, responses = retained(), []
    for target in (foreign.pk, MISSING):
        body = {**prepared.body, field: target} if where == "body" else prepared.body
        query = {**prepared.query, field: target} if where == "query" else prepared.query
        with no_domain_writes(route_name=op.bare_name):
            responses.append(send(client, op, body=body, query=query, bindings=prepared.bindings))
        assert retained() == before
    return responses, prepared
