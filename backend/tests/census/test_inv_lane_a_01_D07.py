"""D07 inventory lane A probes (obligations 3 and 4): one request input per case, after the admitted HOME control.

`value_probe` is the tested twin of `inv_probe_D07.id_probe` with explicit local/foreign VALUES (a body field or a query key
whose model has no tenant-owned `local_row`, e.g. the tenant itself): the unmodified HOME request is admitted, then exactly
one input is replaced by a real object of the other tenant and by a missing id; no domain write, no seeded row changed.

Expectations (`EXPECT`):
* `conceal`: both answers are the SAME typed 404 `not_found` (canonical, CENSUS-D07-2).
* `filter`: a query filter on an already tenant-scoped list: both answers are the SAME 2xx body (a foreign id selects exactly
  what a missing id selects: nothing, and no row of the other tenant is visible).
* `retired`: the route is retired for every caller (`certifications_retired`, 410 before authentication): the same 410 for
  the local, the foreign and the missing value.
"""
import pytest

from tests.census.adapters.d07_factory import prepare
from tests.census.guard_census_D07 import domain_audit_count, no_domain_writes
from tests.census.inv_lane_a_02_D07 import CASES, EXPECT, defect_marks, local_foreign
from tests.census.inv_probe_D07 import admitted, early, platform_only, refusal_pair, worlds
from tests.census.inventory_census_D07 import MISSING, answer, operations, send
from tests.census.test_objects_census_D07 import object_world  # noqa: F401  (module fixture)

pytestmark = [pytest.mark.django_db, pytest.mark.area_tenancy, pytest.mark.inv_lane_a]


def operation(name, method):
    return next(op for op in operations() if op.bare_name == name and op.method == method)


def value_probe(op, field, where, transport, object_world, pair):
    home, away = worlds(object_world)
    client = object_world.clients[transport]
    local, foreign = pair(home, away)
    prepared = prepare(op, home, transport=transport, values={field: local} if where == "body" else None)
    if where == "query":
        prepared.query = {**(prepared.query or {}), field: local}
    if not platform_only(op) and not early(op):
        admitted(op, client, prepared)

    def retained():
        return ([type(row)._base_manager.filter(pk=row.pk).values().get()
                 for world in (home, away) for row in world.objects.values()], domain_audit_count())

    before, responses = retained(), []
    for target in (foreign, MISSING):
        body = {**prepared.body, field: target} if where == "body" else prepared.body
        query = {**prepared.query, field: target} if where == "query" else prepared.query
        with no_domain_writes(route_name=op.bare_name):
            responses.append(send(client, op, body=body, query=query, bindings=prepared.bindings))
        assert retained() == before
    return responses


class FieldKeyedRefusalDefect(AssertionError):
    """A relation answers a field-keyed 400 (`invalid` / `does_not_exist`) instead of the canonical 404 (CENSUS-D07-2 family)."""


def params():
    return [pytest.param(case, transport, id=transport + "-" + case["id"], marks=defect_marks(case, transport, FieldKeyedRefusalDefect))
            for case in CASES for transport in ("browser", "native")]


@pytest.mark.parametrize("case,transport", params())
def test_request_input_has_real_foreign_and_missing_probes(case, transport, object_world):
    from tests.census.assertions_census_D07 import identical_native_refusals
    from tests.census.oracles_census_D07 import foreign_answer
    op = operation(case["op"], case["method"])
    responses = value_probe(op, case["field"], case["where"], transport, object_world, local_foreign(case))
    kind = case["expect"]
    if kind == "tenant":
        for response in responses:
            assert answer(response) == foreign_answer(op, transport), (case["id"], transport, response.data)
        with identical_native_refusals(responses, transport):
            assert refusal_pair(responses), [(answer(r), r.data) for r in responses]
    elif kind == "conceal":
        for response in responses:
            try:
                assert answer(response) == (404, "not_found"), (case["id"], transport, response.data)
            except AssertionError as exc:
                data = getattr(response, "data", None)
                if answer(response)[0] == 400 and isinstance(data, dict) and set(data) == {case["field"]}:
                    raise FieldKeyedRefusalDefect(str(exc)) from exc
                raise
        assert refusal_pair(responses), [(answer(r), r.data) for r in responses]
    elif kind == "filter":
        assert all(200 <= r.status_code < 300 for r in responses), [answer(r) for r in responses]
        assert responses[0].data == responses[1].data, (case["id"], transport)
    else:
        assert [answer(r) for r in responses] == [EXPECT[kind]] * 2, [(answer(r), r.data) for r in responses]


def test_inventory_product_base_relations_are_the_probed_fields():
    """`InventoryProductAdminSerializer.box/category` are the fields its Create/Update subclasses accept as input; the
    census HTTP cases probe them through those subclasses (`test_related_census_D07.relation_cases`). Re-proved on every run:
    the subclass takes the field from the base unchanged and lists it, so the probe's field IS the base's field."""
    from apps.admin_api.serializers_inventory_products import (
        InventoryProductAdminCreateSerializer, InventoryProductAdminSerializer, InventoryProductAdminUpdateSerializer)
    for sub in (InventoryProductAdminCreateSerializer, InventoryProductAdminUpdateSerializer):
        assert issubclass(sub, InventoryProductAdminSerializer)
        for name in ("box", "category"):
            assert name in sub.Meta.fields, (sub, name)
            assert name not in sub._declared_fields or (
                sub._declared_fields[name] is InventoryProductAdminSerializer._declared_fields.get(name)), (sub, name)
