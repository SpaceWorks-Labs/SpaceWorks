"""D07-INV lane C: foreign and missing ids of request-input relations (obligations 2 and 4; payments, accounts, operations, boxes).

Each case is one body field of a valid LOCAL command: the unhinted HOME request is admitted first (`inv_probe_D07.id_probe`), then the
field takes a real object of the other tenant and a missing id. Decided answer: the canonical 404 `not_found`, identical for both, with
no domain write and no change to a seeded row. DRF's field-keyed 400 `does_not_exist` (or a hand-written 400 naming the field) is the
established strict xfail `RelatedConcealmentDefect` (CENSUS-D07-2), never a pass. The platform route of `NativeAppSerializer.makerspace`
has no tenant actor: its probe proves a tenant caller is refused identically before the field is read.
"""
import pytest
from django.apps import apps

from tests.census.assertions_census_D07 import RelatedConcealmentDefect, UnscopedRelationDefect
from tests.census.inv_lane_c_01_D07 import RELATION_ANSWER, RELATION_CASES
from tests.census.inventory_census_D07 import MISSING, answer, operations, send
from tests.census.test_objects_census_D07 import object_world  # noqa: F401  (module fixture)

pytestmark = [pytest.mark.django_db, pytest.mark.area_tenancy, pytest.mark.inv_payments, pytest.mark.inv_accounts,
              pytest.mark.inv_operations, pytest.mark.inv_boxes]


def home_control(op, client, prepared):
    """The unhinted HOME request succeeds with the declared status (the status, not the body `code`: a Box body carries its own `code`)."""
    from django.db import transaction
    from tests.census.assertions_census_D07 import rollback_block, success_contract
    from tests.census.assertions_census_D07 import ControlRefused
    from tests.census.inv_probe_D07 import early, platform_only
    if platform_only(op) or early(op):
        return
    status = success_contract(op)[0]
    with rollback_block():
        response = send(client, op, body=prepared.body, bindings=prepared.bindings, query=prepared.query)
        transaction.set_rollback(True)
    if response.status_code != status:
        raise ControlRefused((op.key, "home control failed", status, answer(response), response.data))


def probe(op, field, model, transport, object_world):
    """`inv_probe_D07.id_probe` with the status-only home control; returns [foreign, missing] responses."""
    from tests.census.adapters.d07_factory import prepare
    from tests.census.adapters.d07_models import local_row
    from tests.census.guard_census_D07 import domain_audit_count, no_domain_writes
    from tests.census.inv_probe_D07 import worlds

    home, away = worlds(object_world)
    client = object_world.clients[transport]
    local = local_row(model, home)
    if model._meta.label == "organizations.Organization":  # a sponsor's organization must be linked to the addressed space
        from apps.organizations.models import OrganizationMakerspace
        from apps.tenant_migration.gate_runtime import boundary_tenant_write
        with boundary_tenant_write(home.space.pk):
            OrganizationMakerspace.objects.get_or_create(
                organization=local, makerspace=home.space, defaults={"relationship": OrganizationMakerspace.Relationship.AFFILIATE})
    if op.bare_name == "container-detail":  # a box may not be its own parent: the parent is a second box of the home space
        from apps.boxes.models import Box
        from apps.tenant_migration.gate_runtime import boundary_tenant_write
        with boundary_tenant_write(home.space.pk):
            local = Box.objects.create(makerspace=home.space, label="D07 lane C parent")
    prepared = prepare(op, home, transport=transport, values={field: local.pk})
    foreign = local_row(model, away)
    home_control(op, client, prepared)

    def retained():
        return ([type(row)._base_manager.filter(pk=row.pk).values().get()
                 for each in (home, away) for row in each.objects.values()], domain_audit_count())

    before, responses = retained(), []
    for target in (foreign.pk, MISSING):
        try:
            with no_domain_writes(route_name=op.bare_name):
                responses.append(send(client, op, body={**prepared.body, field: target}, query=prepared.query, bindings=prepared.bindings))
        except AssertionError as exc:  # the write guard fired: the foreign/missing id was ACCEPTED and a row was written
            raise UnscopedRelationDefect(str(exc)) from exc
        assert retained() == before
    return responses


def field_keyed(response, field):
    """A 400 that names the relation field (DRF `does_not_exist`, or a hand-written `{code, field}` body)."""
    data = getattr(response, "data", None)
    return response.status_code == 400 and isinstance(data, dict) and (field in data or data.get("field") == field
                                                                         or any(field in str(value) for value in data.values()))


def operation(name, method):
    return next(op for op in operations() if op.bare_name == name and op.method == method)


def parameters():
    result = []
    for name, method, field, model, defect in RELATION_CASES:
        marks = [pytest.mark.xfail(strict=True, raises=(RelatedConcealmentDefect, UnscopedRelationDefect), reason=defect)] if defect else []
        result.append(pytest.param(name, method, field, model, id=name + "@@" + method + "@@" + field, marks=marks))
    return result


@pytest.mark.parametrize("name,method,field,model", parameters())
@pytest.mark.parametrize("transport", ["browser", "native"])
def test_request_relation_conceals_foreign_and_missing_value(name, method, field, model, transport, object_world):
    op = operation(name, method)
    responses = probe(op, field, apps.get_model(model), transport, object_world)
    for response in responses:
        if field_keyed(response, field):
            raise RelatedConcealmentDefect((op.key, field, transport, response.data))
        assert answer(response) == RELATION_ANSWER.get((name, method, field), (404, "not_found")), (op.key, field, transport, response.data)
    assert responses[0].data == responses[1].data
