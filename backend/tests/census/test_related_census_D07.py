"""Resolver-selected inventory role and serializer-related-ID contracts."""
import ast
import inspect
from pathlib import Path
from types import SimpleNamespace

import pytest
from django.db import transaction
from rest_framework import serializers

from apps.accounts.delegated_routes import PLATFORM_ONLY, route_class
from apps.admin_api.views_inventory_products import InventoryDetailView, InventoryListCreateView
from apps.admin_api.views_assets import InventoryAssetDetailView
from apps.admin_api.serializers_inventory_assets import InventoryAssetAdminUpdateSerializer
from apps.boxes.models import Box
from apps.inventory.models import Category, InventoryAsset, InventoryProduct
from apps.makerspaces.role_catalog import ROLE_CATALOG
from tests.census.assertions_census_D07 import (
    LocalRoleRefusalDefect, RelatedConcealmentDefect, UnscopedRelationDefect,
    canonical_asset_relation_refusal, canonical_related_refusal, role_response,
)
from tests.census.inventory_census_D07 import (
    BACKEND, MISSING, answer, clients_for, kwargs_for, operations, send,
)
from tests.census.adapters import d07_round10_controls as round10
from tests.census.source_census_D07 import source_trees
from tests.fixed_roles.helpers import staff_account
from tests.fixed_roles.test_role_access_matrix import IMPLIED_FOR, STORED
from tests.modules.switch_matrix_helpers import MODULE_KEYS, live_space
from tests.census.guard_census_D07 import domain_audit_count, no_domain_writes

pytestmark = [pytest.mark.django_db, pytest.mark.area_inventory, pytest.mark.area_tenancy]

# A case is registered by the exact callback class and method. Adding a method to
# this class does not enroll it automatically; adding another alias does.
# Platform-only is a reviewed source policy: none of the tenant catalogue roles
# confers platform authority. None records that expectation, not an exemption.
ROLE_HTTP_CASES = {
    op.key: (None if route_class(op.bare_name) == PLATFORM_ONLY else "view_inventory")
    for op in operations() if route_class(op.bare_name) == PLATFORM_ONLY
    or (op.cls in {InventoryListCreateView, InventoryDetailView} and op.method == "GET")
}
RELATION_MODELS = {Category: {"name": "D07 category"}, Box: {"label": "D07 box"}}


def writes():
    return tuple(op for op in operations() if
                 (op.cls is InventoryListCreateView and op.method == "POST") or
                 (op.cls in {InventoryDetailView, InventoryAssetDetailView} and op.method == "PATCH"))


def write_serializer_class(op):
    if op.cls is InventoryAssetDetailView:
        return InventoryAssetAdminUpdateSerializer
    view = op.cls()
    view.request = SimpleNamespace(method=op.method, user=None)
    return view.get_serializer_class()


def writable_relations(op, actor):
    view = op.cls()
    view.request = SimpleNamespace(method=op.method, user=actor)
    view.kwargs = kwargs_for(op)
    serializer = write_serializer_class(op)(context={"request": view.request, "view": view})
    return {name: field for name, field in serializer.fields.items()
            if isinstance(field, serializers.RelatedField) and not field.read_only}


def relation_cases():
    return [(op, name) for op in writes() for name in writable_relations(op, None)]


def bound_related_declarations():
    """Credit only the exact class/field exercised by a real HTTP parameter."""
    trees, result = dict(source_trees()), set()
    for op, name in relation_cases():
        for cls in write_serializer_class(op).__mro__:
            if cls.__module__ == "builtins":
                continue
            filename = inspect.getsourcefile(cls)
            if filename is None:
                continue
            path = Path(filename).resolve()
            if not path.is_relative_to(BACKEND):
                continue
            relative = path.relative_to(BACKEND).as_posix()
            for node in ast.walk(trees[relative]):
                if not isinstance(node, ast.ClassDef) or node.name != cls.__name__:
                    continue
                for item in node.body:
                    if (isinstance(item, ast.Assign) and isinstance(item.value, ast.Call)
                            and any(isinstance(target, ast.Name) and target.id == name for target in item.targets)):
                        constructor = getattr(item.value.func, "attr", getattr(item.value.func, "id", ""))
                        if constructor.endswith("RelatedField"):
                            result.add((relative, item.value.lineno, constructor))
    from tests.census.inv_lanes_D07 import merged_set  # D07 inventory lanes: shard-only registration
    return result | merged_set("RELATED_DECLARATIONS")


def relation_parameters():
    result = []
    for op, name in relation_cases():
        if op.cls is InventoryAssetDetailView:
            mark = pytest.mark.xfail(strict=True, raises=(UnscopedRelationDefect, RelatedConcealmentDefect),
                reason="CENSUS-D07-4: asset box lookup is unscoped and returns noncanonical field errors")
        else:
            mark = pytest.mark.xfail(strict=True, raises=RelatedConcealmentDefect,
                reason="CENSUS-D07-2: related-field validation returns 400 instead of canonical 404")
        result.append(pytest.param(op, name, id=op.method + ":" + op.path + ":" + name, marks=mark))
    return result


def role_parameters():
    result = []
    for op in operations():
        if op.key not in ROLE_HTTP_CASES:
            continue
        for role in ROLE_CATALOG:
            marks = []
            held = STORED[role.slug] | IMPLIED_FOR.get(role.slug, set())
            if (op.cls is InventoryDetailView and ROLE_HTTP_CASES[op.key] not in held
                    and role.slug != "member"):
                marks.append(pytest.mark.xfail(strict=True, raises=LocalRoleRefusalDefect,
                    reason="CENSUS-D07-3: local staff lacking view_inventory get 404 instead of 403"))
            result.append(pytest.param(op, role, id=op.path + ":" + role.slug, marks=marks))
    return result


@pytest.fixture(scope="module")
def related_world(django_db_setup, django_db_blocker):
    with django_db_blocker.unblock(), transaction.atomic():
        home = live_space("d07-related-home", MODULE_KEYS)
        away = live_space("d07-related-away", MODULE_KEYS)
        actors = {role.slug: staff_account(home, "d07-related-" + role.slug, role.slug) for role in ROLE_CATALOG}
        clients = {slug: clients_for(actor, home) for slug, actor in actors.items()}
        foreign = {model: model.objects.create(makerspace=away, **values) for model, values in RELATION_MODELS.items()}
        local = {model: model.objects.create(makerspace=home, **values) for model, values in RELATION_MODELS.items()}
        product = InventoryProduct.objects.create(makerspace=home, name="D07 product", tracking_mode="individual",
                                                  total_quantity=1, available_quantity=1)
        asset = InventoryAsset.objects.create(makerspace=home, product=product, asset_tag="D07 local asset")
        yield SimpleNamespace(home=home, away=away, actors=actors, clients=clients, foreign=foreign, local=local,
                              product=product, asset=asset)
        transaction.set_rollback(True)


@pytest.mark.parametrize("op,role", role_parameters())
@pytest.mark.parametrize("transport", ["browser", "native"])
def test_staff_operations_enforce_their_action_for_every_role(op, role, transport, related_world, settings):
    # An off managed-hosting switch refuses before permissions. Enable it to
    # prove the role boundary instead of mistaking a feature 404 for role denial.
    if op.cls.__module__.startswith("apps.managed_hosting."):
        settings.MANAGED_PLANS_ENABLED = True
    allowed = ROLE_HTTP_CASES[op.key] in STORED[role.slug] | IMPLIED_FOR.get(role.slug, set())
    if (op.bare_name, op.method) == ("platform-tenant-report-download", "POST"):
        # Its credential is a one-use form ticket (a JSON post is 415 for everyone), so the role is proved with one.
        world = SimpleNamespace(transports=related_world.clients)
        round10.assert_aggregate_download_refused(op, world, (role,), transport)
        return
    before = domain_audit_count()
    with no_domain_writes(route_name=op.bare_name):
        response = send(related_world.clients[role.slug][transport], op, tenant=related_world.home.pk,
                        object_id=related_world.product.pk)
    assert domain_audit_count() == before
    from tests.census.oracles_census_D07 import role_answer
    expected = role_answer(op, allowed)
    with role_response(response, expected):
        assert answer(response) == expected, (op.key, role.slug, transport, response.data)
    if allowed and op.cls is InventoryListCreateView:
        assert response.data["count"] == 1
        assert [row["id"] for row in response.data["results"]] == [related_world.product.pk]
    elif allowed:
        assert response.data["id"] == related_world.product.pk
        assert response.data["makerspace"] == related_world.home.pk


@pytest.mark.parametrize("op,name", relation_parameters())
@pytest.mark.parametrize("transport", ["browser", "native"])
def test_each_writable_related_field_conceals_foreign_and_missing_id(op, name, transport, related_world):
    actor = related_world.actors["space_manager"]
    fields = writable_relations(op, actor)
    assert fields, op.key
    assert {field.get_queryset().model for field in fields.values()} <= set(RELATION_MODELS), "Add a fixture for the new related model"
    def retained():
        return (list(InventoryProduct.objects.order_by("pk").values()),
                list(InventoryAsset.objects.order_by("pk").values()), domain_audit_count())

    from tests.census.adapters.d07_factory import related_request
    prepared = related_request(op, related_world, name, transport)
    before = retained()
    field, responses = fields[name], []
    for target in (related_world.foreign[field.get_queryset().model].pk, MISSING):
        body = {**prepared.body, name: target}
        with no_domain_writes(route_name=op.bare_name):
            response = send(related_world.clients["space_manager"][transport], op,
                            tenant=related_world.home.pk,
                            object_id=(related_world.asset.pk if op.cls is InventoryAssetDetailView
                                       else related_world.product.pk), body=body)
        assert retained() == before
        responses.append(response)
    for index, response in enumerate(responses):
        if op.cls is InventoryAssetDetailView:
            with canonical_asset_relation_refusal(response, "invalid" if index == 0 else "does_not_exist"):
                assert answer(response) == (404, "not_found"), (op.key, name, transport, response.data)
        else:
            with canonical_related_refusal(response, name):
                assert answer(response) == (404, "not_found"), (op.key, name, transport, response.data)
    assert responses[0].data == responses[1].data


def test_selected_serializer_related_fields_all_have_real_foreign_fixtures(related_world):
    # Kept outside the xfail: fixture/discovery failures must remain ordinary reds.
    for op in writes():
        fields = writable_relations(op, related_world.actors["space_manager"])
        assert fields
        assert {field.get_queryset().model for field in fields.values()} <= set(RELATION_MODELS)
    assert {(op.key, name) for op, name in relation_cases()} == {
        (op.key, name) for op in writes()
        for name in writable_relations(op, related_world.actors["space_manager"])}
