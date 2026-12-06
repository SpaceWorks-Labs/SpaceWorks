"""D07 inventory lane E: executed probes for the serializer relation, its declaration and the scalar request-id reads.

Every case builds a valid LOCAL command through the shared factory, proves the unmodified HOME request is admitted
(`inv_probe_D07.admitted`), then replaces ONE input by a real foreign object and by a missing id: the answers must be the
SAME typed refusal (no existence oracle), no domain write happens and no seeded row changes.

`default_plan` follows the established CENSUS-D07-2 pattern: the canonical answer is 404 `not_found`; the field-keyed 400
`does_not_exist` (DRF's related-pk error) is the strict xfail `RelatedConcealmentDefect`.
"""
import pytest

from tests.census.assertions_census_D07 import RelatedConcealmentDefect, canonical_related_refusal
from tests.census.guard_census_D07 import domain_audit_count, no_domain_writes
from tests.census.inv_probe_D07 import admitted, early, id_probe, platform_only, refusal_pair, worlds
from tests.census.inventory_census_D07 import MISSING, answer, operations, send
from tests.census.test_objects_census_D07 import object_world  # noqa: F401  (module fixture)

pytestmark = [pytest.mark.django_db, pytest.mark.area_tenancy, pytest.mark.inv_lane_e]

RELATION = [("admin-membership-admission", "PATCH", "makerspaces.MembershipPlan", "default_plan")]


def operation(name, method):
    return next(op for op in operations() if op.bare_name == name and op.method == method)


@pytest.mark.parametrize("name,method,label,field", [
    pytest.param(*row, id=row[0] + ":" + row[3],
                 marks=pytest.mark.xfail(strict=True, raises=RelatedConcealmentDefect,
                                         reason="CENSUS-D07-2: related-field validation returns 400 instead of canonical 404"))
    for row in RELATION])
@pytest.mark.parametrize("transport", ["browser", "native"])
def test_relation_input_conceals_a_foreign_and_missing_id(name, method, label, field, transport, object_world):
    from django.apps import apps
    op = operation(name, method)
    responses, _prepared = id_probe(op, field, apps.get_model(label), transport, object_world)
    for response in responses:
        with canonical_related_refusal(response, field):
            assert answer(response) == (404, "not_found"), (op.key, field, transport, response.data)
    assert responses[0].data == responses[1].data


# Obligation 3: scalar request-id reads that NARROW a list already bound to the caller's scope. A foreign id and a missing id
# must give the SAME answer (a 200 narrowed to nothing, or one typed refusal), never rows of another tenant.
SCALARS = [
    ("member-shop-orders", "GET", "makerspace_id", "space"),
    ("admin-shop-movements", "GET", "variant_id", "shop.ShopVariant"),
    ("direct-loans", "GET", "id", "hardware_requests.PublicToolLoan"),
]


def scalar_values(kind, home, away):
    if kind == "space":
        return home.space.pk, away.space.pk
    from django.apps import apps
    from tests.census.adapters.d07_models import local_row
    model = apps.get_model(kind)
    return local_row(model, home).pk, local_row(model, away).pk


@pytest.mark.parametrize("name,method,key,kind", [pytest.param(*row, id=row[0] + ":" + row[2]) for row in SCALARS])
@pytest.mark.parametrize("transport", ["browser", "native"])
def test_scalar_id_read_gives_foreign_and_missing_the_same_answer(name, method, key, kind, transport, object_world):
    from tests.census.adapters.d07_factory import prepare

    op = operation(name, method)
    home, away = worlds(object_world)
    client = object_world.clients[transport]
    local, foreign = scalar_values(kind, home, away)
    prepared = prepare(op, home, transport=transport)
    prepared.query = {**(prepared.query or {}), key: local}
    # An account-level member route has no makerspace target, so a native client does not send X-Makerspace-Id for it and the
    # selection is refused when it does ('Makerspace target could not be resolved'); the same rule D02 prepares with.
    credentials = dict(client._credentials)
    if transport == "native" and op.path.startswith("/api/v1/member/") and "<int:makerspace_id>" not in op.path:
        client.credentials(**{name: value for name, value in credentials.items() if name != "HTTP_X_MAKERSPACE_ID"})
    responses = []
    try:
        if not platform_only(op) and not early(op):
            admitted(op, client, prepared)
        for target in (foreign, MISSING):
            with no_domain_writes(route_name=op.bare_name):
                responses.append(send(client, op, body=prepared.body, bindings=prepared.bindings,
                                      query={**prepared.query, key: target}))
    finally:
        client.credentials(**credentials)
    assert refusal_pair(responses), [(answer(row), row.data) for row in responses]
    for response in responses:
        if response.status_code == 200:
            data = response.data
            rows = data.get("results", data) if isinstance(data, dict) else data
            assert not rows, (op.key, key, transport, "a foreign/missing id returned rows")
