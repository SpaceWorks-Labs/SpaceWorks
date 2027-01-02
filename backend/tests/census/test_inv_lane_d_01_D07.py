"""D07-INV lane D: foreign and missing ids of machine request inputs (obligations 2, 3 and 4).

Every case is one body field (or one query key) of a valid LOCAL command: the unhinted HOME request is admitted first,
then the field takes a real object of the other tenant and a missing id. The decided answer is the canonical 404
`not_found`, identical for both, with no domain write and no change to a seeded row. DRF's field-keyed 400
`does_not_exist` is the established strict xfail `RelatedConcealmentDefect` (CENSUS-D07-2); a foreign id that answers
a DIFFERENT 400 than the missing one is the existence oracle `ForeignIdOracleDefect` (below).
"""
import pytest
from django.apps import apps

from tests.census.assertions_census_D07 import RelatedConcealmentDefect, canonical_related_refusal
from tests.census.guard_census_D07 import domain_audit_count, no_domain_writes
from tests.census.inv_probe_D07 import admitted, early, platform_only, worlds
from tests.census.inventory_census_D07 import MISSING, answer, operations, send
from tests.census.test_objects_census_D07 import object_world  # noqa: F401  (module fixture)

pytestmark = [pytest.mark.django_db, pytest.mark.area_tenancy, pytest.mark.inv_machines]


class ForeignIdOracleDefect(AssertionError):
    """A foreign id is refused with a different typed 400 than a missing id (the field says which ids exist)."""


# (url name, verb, request field, model, where, extra facts, tracked products needed, expected defect or None)
CASES = (
    ("machine-type-consumables", "POST", "product", "inventory.InventoryProduct", "body", {"unit": "piece"}, True, None),
    ("machine-type-consumables", "POST", "consumable_pool", "machines.MachineConsumablePool", "body", {"unit": "g", "product": None}, False, None),
    ("machine-type-consumable-detail", "PATCH", "product", "inventory.InventoryProduct", "body", {"unit": "piece", "consumable_pool": None}, True, None),
    ("machine-type-consumable-detail", "PATCH", "consumable_pool", "machines.MachineConsumablePool", "body", {"unit": "g", "product": None}, False, None),
    ("admin-machine-consumables", "POST", "product_id", "inventory.InventoryProduct", "body", {}, True, None),
    ("admin-machines", "POST", "machine_type_id", "machines.MachineType", "body", {}, False, None),
    ("machine-materials", "POST", "machine_type", "machines.MachineType", "body", {}, False, None),
    ("machine-materials", "GET", "machine_type_id", "machines.MachineType", "query", {}, False, None),
)


def operation(name, method):
    return next(op for op in operations() if op.bare_name == name and op.method == method)


def parameters():
    result = []
    for case in CASES:
        marks = [] if case[-1] is None else [pytest.mark.xfail(strict=True, raises=case[-1], reason="CENSUS-D07-2 (machines request id)")]
        result.append(pytest.param(*case, id=case[0] + "@@" + case[1] + "@@" + case[2], marks=marks))
    return result


def lane_probe(op, field, model, transport, object_world, *, where, values, tracked):
    """`inv_probe_D07.id_probe` with the extra valid facts and the quantity-tracked stock these commands need."""
    from tests.census.adapters.d07_factory import prepare
    from tests.census.adapters.d07_models import local_row

    home, away = worlds(object_world)
    if tracked:  # the world product is individually tracked; a consumable link draws quantity stock only (rolled back)
        for world in (home, away):
            row = world.objects["inventory.InventoryProduct"]
            type(row).objects.filter(pk=row.pk).update(tracking_mode="quantity")
    client = object_world.clients[transport]
    local, foreign = local_row(model, home), local_row(model, away)
    prepared = prepare(op, home, transport=transport, values={**values, **({field: local.pk} if where == "body" else {})})
    if where == "query":
        prepared.query = {**(prepared.query or {}), field: local.pk}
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
    return responses


@pytest.mark.parametrize("name,method,field,model,where,values,tracked,defect", parameters())
@pytest.mark.parametrize("transport", ["browser", "native"])
def test_machine_request_id_conceals_foreign_and_missing_value(name, method, field, model, where, values, tracked, defect, transport, object_world):
    op = operation(name, method)
    responses = lane_probe(op, field, apps.get_model(model), transport, object_world, where=where, values=values, tracked=tracked)
    for response in responses:
        with canonical_related_refusal(response, field):
            try:
                assert answer(response) == (404, "not_found"), (op.key, field, transport, response.data)
            except AssertionError as exc:
                if defect is ForeignIdOracleDefect and all(answer(row) == (400, None) for row in responses) \
                        and responses[0].data != responses[1].data:
                    raise ForeignIdOracleDefect(str(exc)) from exc
                raise
    assert responses[0].data == responses[1].data
