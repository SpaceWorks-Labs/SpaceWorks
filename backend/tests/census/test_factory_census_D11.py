"""Serializer-generated successful writes plus exact, silent module refusals.

Mounted operations come from the resolver, with separate controller action/status
contracts. The factory supplies no guessed success, audit action or exemption.
"""
import pytest
from django.db import connection

from apps.admin_api.views_categories import CategoryDetailView, CategoryListCreateView
from apps.admin_api.views_inventory_products import InventoryDetailView, InventoryListCreateView
from apps.audit.models import AuditLog
from apps.inventory.models import Category, InventoryProduct
from tests.census.adapters.d11_factory import BODYLESS, prepare_operation, seeded_world
from tests.census.audit_contract_census_D11 import assert_delta, audit_rows
from tests.census.completion_worlds_census_D11 import warm_browser
from tests.census.fixtures_census_D02 import no_network, seed_context  # noqa: F401
from tests.census.input_inventory_census_D09 import operations
from tests.events.conftest import event_test_host  # noqa: F401
from tests.modules.switch_matrix_object_helpers import response_pair
from tests.modules.test_switch_matrix_objects_rest_support import no_domain_writes, switch

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_audit, pytest.mark.area_inventory]
# Exact code contracts: perform_create/perform_update/perform_destroy in these
# controllers. Controller identity selects mounts, never a hand-copied URL list.
ORACLES = {
    (InventoryListCreateView, "POST"): (201, "inventory.created", InventoryProduct),
    (InventoryDetailView, "PATCH"): (200, "inventory.updated", InventoryProduct),
    (CategoryListCreateView, "POST"): (201, "category.created", Category),
    (CategoryDetailView, "PATCH"): (200, "category.updated", Category),
    (CategoryDetailView, "DELETE"): (204, "category.deleted", Category),
}


def writes():
    return tuple(op for op in operations()
                 if (getattr(op.callback, "cls", None), op.method) in ORACLES)


def keys():
    return frozenset((op.name, op.method) for op in writes())


@pytest.fixture
def world():
    # No fixture transaction may hold a source-gate lock across HTTP (613).
    with seed_context(transactional=True):
        yield seeded_world()


def test_factory_contracts_join_live_controllers_and_reasoned_protocol_exceptions():
    mounted = writes()
    assert mounted
    assert {(op.callback.cls, op.method) for op in mounted} == set(ORACLES)
    assert len(keys()) == len(mounted)
    assert set(BODYLESS) <= keys()
    assert all(reason.strip() and "\n" not in reason for reason in BODYLESS.values())


@pytest.mark.parametrize("controller,method", list(ORACLES), ids=[cls.__name__ + ":" + method for cls, method in ORACLES])
@pytest.mark.parametrize("transport", ["browser", "native"])
def test_generated_write_has_exact_effect_and_complete_audit_after_silent_refusal(controller, method, transport, world):
    mounts = [op for op in writes() if (op.callback.cls, op.method) == (controller, method)]
    assert mounts, (controller, method, "Declared controller has no live mount")
    for index, operation in enumerate(mounts):
        selected = world if index == 0 else seeded_world()
        if transport == "browser":
            warm_browser(selected.clients[transport], selected.actor)
        prove(operation, transport, selected)


def prove(operation, transport, world):
    prepared = prepare_operation(operation, world, transport=transport)
    status, action, model = ORACLES[(operation.callback.cls, operation.method)]
    if operation.method == "DELETE":
        assert prepared.body == {}
        assert prepared.serializer is None
        subject = world.objects["category"]
    else:
        assert prepared.serializer.partial is False
        assert prepared.serializer.is_valid() is True
        subject = prepared.serializer.instance
        if operation.method == "PATCH":
            assert subject is not None
            assert subject.makerspace_id == world.space.pk
            if model is Category:
                # An edit that sends no slug writes none; one that sends it keeps the category's own.
                assert prepared.serializer.validated_data.get("slug", subject.slug) == subject.slug
        if operation.callback.cls is CategoryListCreateView:
            assert prepared.serializer.context["makerspace_id"] == world.space.pk

    original = switch(world.space, "public_inventory")
    before = audit_rows()
    with no_domain_writes():
        assert connection.get_autocommit() and not connection.in_atomic_block, "D11 HTTP needs committed setup (613)"
        refused = prepared.send()
    assert response_pair(refused) == (404, "module_disabled"), getattr(refused, "data", None)
    assert refused.data["module"] == "public_inventory"
    assert_delta(before, [])
    switch(world.space, "public_inventory", original=original)

    before, count = audit_rows(), model.objects.count()
    assert connection.get_autocommit() and not connection.in_atomic_block, "D11 HTTP needs committed setup (613)"
    response = prepared.send()
    assert response_pair(response) == (status, None), getattr(response, "data", None)
    assert_delta(before, [action])
    old_ids = {row["id"] for row in before}
    entry = AuditLog.objects.exclude(pk__in=old_ids).get()
    assert (entry.actor_id, entry.makerspace_id) == (world.actor.pk, world.space.pk)
    expected_count = count + (1 if operation.method == "POST" else -1 if operation.method == "DELETE" else 0)
    assert model.objects.count() == expected_count
    if operation.method == "DELETE":
        assert model.objects.filter(pk=subject.pk).exists() is False
    else:
        stored = model.objects.get(pk=response.data["id"])
        assert stored.makerspace_id == world.space.pk
        if subject is not None:
            assert stored.pk == subject.pk
        for name, value in prepared.serializer.validated_data.items():
            assert getattr(stored, name) == value
